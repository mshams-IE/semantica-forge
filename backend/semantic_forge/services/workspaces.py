"""Workspaces: Live (the real estate) and Demo (synthetic packs), side by side in one deployment.

Security is a deployment decision (SF_MODE) and applies the same way in both. A workspace only
decides which content a request sees: its own database of products, traces, checks and tokens,
its own Helios registry and artifacts, its own documents index. Identity, roles, settings,
secrets and the audit trail are shared; every audit event records its workspace.
"""
from __future__ import annotations

import logging
import shutil
from typing import Any

from sqlalchemy import delete, inspect, select

from semantic_forge.app_settings import Mode
from semantic_forge.db import (ConfigEntry, DataProduct, DataProductVersion, DiscoveryRun, GovernanceCheck, LifecycleEvent,
                               OntologyVersion, QueryTrace, ReviewDecision, utcnow)
from semantic_forge.security.identity import Identity, Role

log = logging.getLogger(__name__)

NAMES = ("live", "demo")
COOKIE = "sf_workspace"
HEADER = "X-SF-Workspace"
MIGRATED_KEY = "app.workspaces.demo_migrated"
MOVED = "moved-to-demo"          # registry status left behind in Live for a model moved to Demo


# ---------------------------------------------------------------------------- access
def demo_policy(svc) -> str:  # noqa: ANN001
    return str(svc.config.policy("policy.workspace.demo_access") or "presenters")


def can_open(svc, ident: Identity, name: str) -> bool:  # noqa: ANN001
    if name == "live":
        return True
    if name != "demo":
        return False
    policy = demo_policy(svc)
    if policy == "off":
        return False
    return policy == "everyone" or ident.has(Role.ADMIN, Role.PRESENTER)


def demo_roles(ident: Identity) -> frozenset[Role]:
    """Inside Demo, anyone allowed in can run the whole story (discover, build, review) on synthetic data.
    Administration stays with administrators: settings and roles are shared with Live."""
    return ident.roles | {Role.CONSUMER, Role.MODELER, Role.REVIEWER}


def default_for(svc, ident: Identity) -> str:  # noqa: ANN001
    """Live, except for a fresh trial: demo mode with nothing published in Live yet."""
    if svc.app.mode is Mode.DEMO and can_open(svc, ident, "demo"):
        try:
            if not svc.helios.stores.models.sources():
                return "demo"
        except Exception:  # noqa: BLE001
            return "demo"
    return "live"


def describe(svc, ident: Identity, current: str) -> dict[str, Any]:  # noqa: ANN001
    from semantic_forge.demo import packs
    root = svc.view("live")
    installed = packs.installed_ids(root.config)
    return {"current": current, "default": default_for(root, ident), "policy": demo_policy(root),
            "available": [n for n in NAMES if can_open(root, ident, n)],
            "demo": {"packs": installed, "models": _published(svc.view("demo"))},
            "live": {"models": _published(root)}}


def _published(view) -> int:  # noqa: ANN001
    try:
        return len(view.helios.stores.models.sources())
    except Exception:  # noqa: BLE001
        return 0


# ---------------------------------------------------------------------------- moving content
def _copy_rows(src_db, dst_db, model, where) -> list:  # noqa: ANN001
    """Copy matching rows to the other workspace's database (skipping ids it already has); return their keys."""
    cols = [c.key for c in inspect(model).mapper.column_attrs]
    pk = inspect(model).primary_key[0].name
    with src_db.session() as s:
        rows = [{c: getattr(r, c) for c in cols} for r in s.scalars(select(model).where(where))]
    if rows:
        with dst_db.session() as d:
            have = set(d.scalars(select(getattr(model, pk)).where(getattr(model, pk).in_([r[pk] for r in rows]))))
            for r in rows:
                if r[pk] not in have:
                    d.add(model(**r))
    return [r[pk] for r in rows]


def migrate_demo_out_of_live(root) -> dict:  # noqa: ANN001
    """Once, on the first start with workspaces: demo packs installed into Live move to Demo, with
    everything built on them (products, traces, checks, ontology, discovery runs, revisions).
    Nothing is deleted: rows are copied before they are removed, artifacts are moved, not erased."""
    from semantic_forge.demo import packs
    with root.shared_db.session() as s:
        if s.get(ConfigEntry, MIGRATED_KEY) is not None:
            return {}
    demo = root.view("demo")
    installed = packs.installed_ids(root.config)
    moved: dict[str, Any] = {}
    live_reg = root.helios.registry() if installed else None
    for pack_id in installed:
        if live_reg is None or live_reg.registered_model(pack_id) is None:
            continue
        moved[pack_id] = _move_pack(root, demo, pack_id)
    with root.shared_db.session() as s:
        s.add(ConfigEntry(key=MIGRATED_KEY, value={"at": utcnow().isoformat(), "moved": list(moved)}, updated_by="system", updated_at=utcnow()))
    if moved:
        root.helios.reload()
        demo.helios.reload()
        root.audit.record("system", "workspace.demo_moved", details={"packs": moved})
        log.info("moved demo packs from Live to the Demo workspace: %s", moved)
    return moved


def _move_pack(root, demo, pack_id: str) -> dict:  # noqa: ANN001
    from semantic_forge.demo import packs
    from semantic_forge.demo import seed as demo_seed
    pack = packs.PACKS[pack_id]()
    out: dict[str, Any] = {}
    # 1. Helios: artifacts (every revision) and registry rows
    live_settings, demo_settings = root.helios.settings, demo.helios.settings
    reg, dreg = root.helios.registry(), demo.helios.registry()
    rm = reg.registered_model(pack_id)
    if live_settings.artifact_storage is None:
        src = live_settings.artifacts_dir / "models" / pack_id
        dst = demo_settings.artifacts_dir / "models" / pack_id
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            out["artifacts"] = "moved"
    else:
        out["artifacts"] = "left in the live object store; the pack is reinstalled in Demo"
    ds = reg.data_source(pack.connection)
    if ds is not None and dreg.data_source(ds.id) is None:
        dreg.save_data_source(ds)
    if dreg.registered_model(pack_id) is None:
        dreg.save_model(rm.model, status=rm.status, created_by=rm.created_by)
        for rev in reg.semantic_revisions(pack_id):
            try:
                dreg.save_semantic_revision(rev)
            except Exception as exc:  # noqa: BLE001 - already there
                log.debug("revision %s already in Demo: %s", rev.id, exc)
    reg.save_model(rm.model, status=MOVED, created_by=rm.created_by)
    # 2. content built on the pack
    products = _copy_rows(root.db, demo.db, DataProduct, DataProduct.model_id == pack_id)
    if products:
        _copy_rows(root.db, demo.db, DataProductVersion, DataProductVersion.product_id.in_(products))
        _copy_rows(root.db, demo.db, LifecycleEvent, LifecycleEvent.product_id.in_(products))
    traces = _copy_rows(root.db, demo.db, QueryTrace, QueryTrace.model_id == pack_id)
    checks = _copy_rows(root.db, demo.db, GovernanceCheck,
                        GovernanceCheck.target.in_([pack_id, f"{pack_id}-demo", *products]))
    onto = _copy_rows(root.db, demo.db, OntologyVersion, OntologyVersion.model_id == pack_id)
    runs = _copy_rows(root.db, demo.db, DiscoveryRun, DiscoveryRun.data_source_id == pack.connection)
    if runs:
        _copy_rows(root.db, demo.db, ReviewDecision, ReviewDecision.run_id.in_(runs))
    with root.db.session() as s:
        if runs:
            s.execute(delete(ReviewDecision).where(ReviewDecision.run_id.in_(runs)))
            s.execute(delete(DiscoveryRun).where(DiscoveryRun.id.in_(runs)))
        if products:
            s.execute(delete(LifecycleEvent).where(LifecycleEvent.product_id.in_(products)))
            s.execute(delete(DataProductVersion).where(DataProductVersion.product_id.in_(products)))
            s.execute(delete(DataProduct).where(DataProduct.id.in_(products)))
        if traces:
            s.execute(delete(QueryTrace).where(QueryTrace.id.in_(traces)))
        if checks:
            s.execute(delete(GovernanceCheck).where(GovernanceCheck.id.in_(checks)))
        if onto:
            s.execute(delete(OntologyVersion).where(OntologyVersion.id.in_(onto)))
    out.update(products=len(products), traces=len(traces), checks=len(checks), ontology_versions=len(onto), discovery_runs=len(runs))
    # 3. the pack's documents leave the Live index; Demo gets its own copy below
    out["documents_removed_from_live"] = packs.remove_documents(root, pack_id)
    demo.helios.reload()
    if out.get("artifacts") != "moved":
        packs.install(pack_id, demo_dir=demo.app.demo_dir, runtime=demo.helios, config=demo.config, actor="system")
    packs.install_extras(demo, pack_id, "system")
    demo_seed.seed(demo, pack_id, "system")
    return out


# ---------------------------------------------------------------------------- reset and remove
def remove_demo(root, actor: str) -> dict:  # noqa: ANN001
    """Delete the Demo workspace's content and the synthetic warehouses; leave an empty Demo behind.
    Live is untouched. The audit trail keeps the Demo workspace's events."""
    from semantic_forge.demo import packs
    old = root.workspaces["demo"]
    removed = packs.forget_all(root, actor)
    old.db.engine.dispose()
    if old.home and old.home.exists():
        shutil.rmtree(old.home)
    root.workspaces["demo"] = root._build_demo()
    root.audit.for_workspace("demo").record(actor, "workspace.demo_removed", details={"packs": removed})
    return {"removed": removed}


def reset_demo(root, actor: str, pack_ids: list[str] | None = None) -> dict:  # noqa: ANN001
    """Back to a clean demo: remove everything, then reinstall the packs (as a job in the new Demo)."""
    from semantic_forge.demo import packs
    wanted = [p for p in (pack_ids if pack_ids is not None else packs.installed_ids(root.config)) if p in packs.PACKS] or ["refinery"]
    remove_demo(root, actor)
    demo = root.workspaces["demo"]

    def run(ctx, params: dict) -> dict:  # noqa: ANN001
        out = {}
        for i, p in enumerate(params["packs"]):
            ctx.progress("install", i / len(params["packs"]), f"Installing {p}")
            out[p] = packs.install_all(demo, p, actor, rebuild=True)
        return {"packs": out}
    job = demo.jobs.submit("demo.reset", {"packs": wanted}, actor, run)
    demo.audit.record(actor, "workspace.demo_reset", details={"packs": wanted, "job": job})
    return {"job": job, "packs": wanted}
