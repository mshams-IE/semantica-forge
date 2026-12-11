"""AI semantic discovery on Helios: harvest → profile (+ key scout) → propose, as resumable
background jobs. The documents each stage produces stay in Helios's run store; Semantic
Forge keeps the run's objective, scope, status and a summary."""
from __future__ import annotations

import logging
import re
import time
from typing import Any

from sqlalchemy import desc, select

from semantic_forge.app_settings import Mode
from semantic_forge.db import DiscoveryRun, utcnow
from semantic_forge.security.identity import Identity
from semantic_forge.services.jobs import Cancelled, JobContext

log = logging.getLogger(__name__)
MODEL_ID = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
STAGES = ("harvest", "profile", "propose")


class DiscoveryInputError(ValueError):
    pass


class DiscoveryService:
    def __init__(self, svc):  # noqa: ANN001 - Services
        self.svc = svc

    # ------------------------------------------------------------------ helios handles
    @property
    def settings(self):  # noqa: ANN201
        return self.svc.helios.settings

    def runs(self):  # noqa: ANN201
        from helios_cortex.runs import RunStore
        return RunStore.from_settings(self.settings)

    def caller_for(self, ident: Identity | None, connection_ref: str):  # noqa: ANN201
        """Discovery runs as the modeler when the connection runs queries as the caller, so a
        modeler can only discover what the warehouse lets them see; else as the service."""
        conn = self.settings.connection(connection_ref)
        if ident is None or conn is None or conn.identity.value == "service":
            return None
        return self.svc.helios.caller(ident)

    # ------------------------------------------------------------------ start / resume
    def start(self, ident: Identity, *, data_source_id: str, databases: list[str], tables: list[str] | None,
              model_id: str, model_name: str, objective: str = "", domain: str = "",
              allow_large: bool = False) -> dict:
        from helios_cortex.domain import DataSourceReference, Model
        from helios_model.discovery import new_run_id
        if not MODEL_ID.match(model_id):
            raise DiscoveryInputError("model id: lower case letters, digits and _ (2-63 characters), starting with a letter")
        reg = self.svc.helios.registry()
        source = reg.data_source(data_source_id)
        if source is None:
            raise DiscoveryInputError(f"no data source {data_source_id!r}")
        tables = [t for t in (tables or []) if t]
        max_tables = int(self.svc.config.policy("policy.discovery.max_tables"))
        if tables and len(tables) > max_tables:
            raise DiscoveryInputError(f"{len(tables)} tables selected; the policy allows {max_tables} per run")
        if not databases:
            databases = sorted({t.split(".", 1)[0] for t in tables})
        if not databases:
            raise DiscoveryInputError("choose a database or tables to discover")
        existing = reg.registered_model(model_id)
        status = existing.status if existing else "draft"
        reg.save_model(Model(model_id, model_name or model_id, (DataSourceReference(data_source_id, tuple(tables)),),
                             description=objective[:2000]), status=status, created_by=ident.username)
        runs = self.runs()
        run_id = new_run_id()
        while runs.load(run_id, "harvest") is not None or self._row(run_id):
            time.sleep(1.0)
            run_id = new_run_id()
        with self.svc.db.session() as s:
            s.add(DiscoveryRun(id=run_id, model_id=model_id, data_source_id=data_source_id, objective=objective[:4000],
                               domain=domain[:200], databases=databases, tables=tables, status="created",
                               created_by=ident.username, summary={"allow_large": allow_large}))
        self.svc.audit.record(ident.username, "discovery.start", target=run_id,
                              details={"model": model_id, "source": data_source_id, "tables": len(tables), "databases": databases})
        return self._submit(ident, run_id, allow_large)

    def resume(self, ident: Identity, run_id: str, *, allow_large: bool | None = None, exclude: list[str] | None = None) -> dict:
        row = self._row(run_id)
        if not row:
            raise DiscoveryInputError(f"no discovery run {run_id!r}")
        if exclude:
            runs = self.runs()
            harvest = runs.load(run_id, "harvest")
            if harvest is None:
                raise DiscoveryInputError("nothing harvested yet to exclude from")
            harvest["tables"] = [t for t in harvest["tables"] if f"{t['database']}.{t['table']}" not in set(exclude)]
            runs.write(run_id, "harvest", harvest)
        allow = row["summary"].get("allow_large", False) if allow_large is None else allow_large
        self.svc.audit.record(ident.username, "discovery.resume", target=run_id, details={"exclude": exclude or [], "allow_large": allow})
        return self._submit(ident, run_id, allow)

    def _submit(self, ident: Identity, run_id: str, allow_large: bool) -> dict:
        job_id = self.svc.jobs.submit("discovery", {"run_id": run_id, "allow_large": allow_large}, ident.username,
                                      lambda ctx, params: self._run(ctx, params, ident))
        self._update(run_id, job_id=job_id)
        return {"run_id": run_id, "job": job_id}

    # ------------------------------------------------------------------ the job
    def _run(self, ctx: JobContext, params: dict, ident: Identity) -> dict:
        from helios_model import Catalog, Profiler, Proposer
        run_id = params["run_id"]
        row = self._row(run_id)
        runs = self.runs()
        settings = self.settings
        reg = self.svc.helios.registry()
        source = reg.data_source(row["data_source_id"])
        caller = self.caller_for(ident, source.connection_ref)
        summary = dict(row["summary"])
        try:
            # ---------------------------------------------------------- harvest
            harvest = runs.load(run_id, "harvest")
            if harvest is None:
                ctx.progress("harvest", 0.05, f"Harvesting {', '.join(row['databases'])} from {source.name}")
                h = Catalog(settings, runs=runs).harvest(source, caller, databases=row["databases"], model_id=row["model_id"],
                                                         tables=row["tables"] or None, run_id=run_id)
                harvest = dict(h.document)
                ctx.progress(message=f"Harvested {len(harvest['tables'])} tables, "
                                     f"{sum(len(t['columns']) for t in harvest['tables'])} columns, "
                                     f"{len(harvest.get('glossary_terms', []))} glossary terms, "
                                     f"{len(harvest.get('queries', {}).get('statements', []))} logged queries")
            summary.update(harvest=_harvest_summary(harvest))
            self._update(run_id, status="harvested", summary=summary)
            ctx.check()
            # ---------------------------------------------------------- guard against uncontrolled scans
            limit = int(self.svc.config.policy("policy.discovery.max_profile_rows"))
            large = [f"{t['database']}.{t['table']}" for t in harvest["tables"] if (t.get("row_count") or 0) > limit]
            if large and not params.get("allow_large"):
                summary["held"] = {"reason": "large_tables", "tables": large, "limit": limit}
                self._update(run_id, status="harvested", summary=summary)
                ctx.progress("held", 0.3, f"Held before profiling: {len(large)} table(s) exceed {limit:,} rows. "
                                          "Exclude them, use a curated view, or allow the full scan.", level="warning")
                return {"run_id": run_id, "held": summary["held"]}
            summary.pop("held", None)
            # ---------------------------------------------------------- profile + key scout
            profile = runs.load(run_id, "profile")
            if profile is None:
                ctx.progress("profile", 0.35, "Profiling columns and verifying candidate keys against the data")
                Profiler(settings, runs=runs).profile(run_id, caller)
                profile = runs.load(run_id, "profile")
                ctx.check()
                ctx.progress("profile", 0.55, "Key scout: checking relationships Helios's naming rules miss")
                from helios_cortex.engines import engine_for
                from helios_model.profile import TableProfiler

                from semantic_forge.services.key_scout import scout
                profiler = TableProfiler(engine_for(settings.connection(harvest["connection_ref"])))
                found = scout(profiler, harvest, profile, caller=caller,
                              max_checks=int(self.svc.config.policy("policy.discovery.max_overlap_checks")))
                runs.write(run_id, "profile", profile)
                ctx.progress(message=f"Key scout: {found['relationships_added']} relationship(s) and "
                                     f"{len(found['primary_keys_added'])} key(s) added after {found['pairs_checked']} checks")
            summary.update(profile=_profile_summary(profile))
            self._update(run_id, status="profiled", summary=summary)
            ctx.check()
            # ---------------------------------------------------------- propose
            if runs.load(run_id, "propose") is None:
                if not self.llm_ready():
                    summary["awaiting"] = "llm"
                    self._update(run_id, status="profiled", summary=summary)
                    ctx.progress("awaiting_llm", 0.6, "Profiled. Connect an LLM in Admin and settings, then resume to draft proposals.",
                                 level="warning")
                    return {"run_id": run_id, "awaiting": "llm"}
                summary.pop("awaiting", None)
                ctx.progress("propose", 0.65, f"Drafting descriptions, roles, joins and metrics with {settings.llm.model}")
                proposer = Proposer(settings, runs=runs, llm=self.llm(context=_context(row)))
                proposer.propose(run_id)
            proposals = Proposer(settings, runs=runs).load(run_id)
            summary.update(propose=proposals.summary())
            self._update(run_id, status="proposed", summary=summary)
            ctx.progress("done", 1.0, "Proposals ready for review")
            return {"run_id": run_id, "proposals": proposals.summary()}
        except Cancelled:
            summary["cancelled"] = True
            self._update(run_id, summary=summary)
            raise
        except Exception:
            self._update(run_id, status="failed", summary=summary)
            raise

    def llm(self, *, context: str | None = None):  # noqa: ANN201
        from helios_cortex.llm import llm_from_settings

        from semantic_forge.services.llm_guard import GuardedLLM
        factory = getattr(self.svc, "llm_factory", None)   # tests inject a recorded client here
        inner = factory() if factory else llm_from_settings(self.settings.llm)
        if inner is None:
            raise DiscoveryInputError("no LLM configured")
        return GuardedLLM(inner, context=context)

    # ------------------------------------------------------------------ records
    def _row(self, run_id: str) -> dict | None:
        with self.svc.db.session() as s:
            r = s.get(DiscoveryRun, run_id)
            return _row_dict(r) if r else None

    def _update(self, run_id: str, **values: Any) -> None:
        with self.svc.db.session() as s:
            r = s.get(DiscoveryRun, run_id)
            for k, v in values.items():
                setattr(r, k, v)
            r.updated_at = utcnow()

    def get(self, run_id: str) -> dict | None:
        row = self._row(run_id)
        if row and row["job_id"]:
            row["job"] = self.svc.jobs.get(row["job_id"])
        return row

    def list(self, limit: int = 100) -> list[dict]:
        with self.svc.db.session() as s:
            return [_row_dict(r) for r in s.scalars(select(DiscoveryRun).order_by(desc(DiscoveryRun.created_at)).limit(limit))]

    def llm_ready(self) -> bool:
        return bool(self.settings.llm.provider) or getattr(self.svc, "llm_factory", None) is not None

    def demo_mode(self) -> bool:
        return self.svc.app.mode is Mode.DEMO


def _context(row: dict) -> str:
    parts = []
    if row.get("domain"):
        parts.append(f"Business domain: {row['domain']}")
    if row.get("objective"):
        parts.append(f"Objective of this model: {row['objective']}")
    return "\n".join(parts)


def _harvest_summary(h: dict) -> dict:
    return {"tables": len(h.get("tables", [])), "columns": sum(len(t["columns"]) for t in h.get("tables", [])),
            "rows": sum(t.get("row_count") or 0 for t in h.get("tables", [])),
            "glossary_terms": len(h.get("glossary_terms", [])),
            "queries": len(h.get("queries", {}).get("statements", [])), "catalog": h.get("catalog_capabilities")}


def _profile_summary(p: dict) -> dict:
    return {"relationships": len(p.get("relationships", [])), "suggested": len(p.get("suggested_relationships", [])),
            "rejected": len(p.get("rejected_candidates", [])),
            "keys": sum(len(t.get("primary_keys", [])) for t in p.get("tables", {}).values()),
            "scout": p.get("semantic_forge_scout")}


def _row_dict(r: DiscoveryRun) -> dict:
    return {"id": r.id, "model_id": r.model_id, "data_source_id": r.data_source_id, "objective": r.objective,
            "domain": r.domain, "databases": r.databases, "tables": r.tables, "status": r.status, "job_id": r.job_id,
            "summary": r.summary or {}, "review_version": r.review_version, "published_revision": r.published_revision,
            "created_by": r.created_by, "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat() if r.updated_at else None}
