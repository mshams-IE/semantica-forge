"""Data product factory: owned, versioned products over approved semantic models, with
lifecycle gates and ODCS v3 contracts. Publishing pins the model revision and freezes the
contract; it never copies data."""
from __future__ import annotations

import difflib
import json
import re
from typing import Any

from sqlalchemy import desc, select

from semantic_forge.db import DataProduct, DataProductVersion, LifecycleEvent, utcnow
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services import contracts, registry

LIFECYCLE = ["draft", "discovery", "review", "approved", "published", "active", "deprecated"]
EDITABLE_STATES = {"draft", "discovery", "review"}
PRODUCT_ID = re.compile(r"^[a-z][a-z0-9-]{1,62}$")
CONSUMERS = ["ai_agents", "bi_dashboards", "notebooks", "applications", "reports"]


class ProductError(ValueError):
    pass


class ProductConflict(RuntimeError):
    pass


def _dict(p: DataProduct) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "domain": p.domain, "owner": p.owner, "steward": p.steward, "status": p.status,
            "model_id": p.model_id, "version": p.version, "spec": p.spec or {}, "created_by": p.created_by,
            "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat() if p.updated_at else None,
            "row_version": p.row_version, "description": (p.spec or {}).get("purpose", "")}


class ProductService:
    def __init__(self, svc):  # noqa: ANN001
        self.svc = svc

    # ------------------------------------------------------------------ read
    def list(self, *, q: str | None = None, status: str | None = None, domain: str | None = None) -> list[dict]:
        with self.svc.db.session() as s:
            query = select(DataProduct).order_by(desc(DataProduct.updated_at))
            if status:
                query = query.where(DataProduct.status == status)
            if domain:
                query = query.where(DataProduct.domain == domain)
            out = [_dict(p) for p in s.scalars(query)]
        if q:
            ql = q.lower()
            out = [p for p in out if ql in json.dumps([p["name"], p["domain"], p["id"], p["owner"], p["spec"].get("purpose", ""),
                                                       p["spec"].get("metrics", []), p["spec"].get("tags", [])]).lower()]
        return out

    def get(self, pid: str) -> dict:
        with self.svc.db.session() as s:
            p = s.get(DataProduct, pid)
            if not p:
                raise ProductError(f"no data product {pid!r}")
            d = _dict(p)
            d["versions"] = [{"version": v.version, "status": v.status, "model_revision": v.model_revision, "note": v.note,
                              "created_by": v.created_by, "created_at": v.created_at.isoformat()}
                             for v in s.scalars(select(DataProductVersion).where(DataProductVersion.product_id == pid).order_by(desc(DataProductVersion.id)))]
            d["events"] = [{"from": e.from_status, "to": e.to_status, "actor": e.actor, "note": e.note, "at": e.at.isoformat()}
                           for e in s.scalars(select(LifecycleEvent).where(LifecycleEvent.product_id == pid).order_by(LifecycleEvent.id))]
        d["contract"] = self.contract(d)
        d["checks"] = self.checks(d)
        d["next"] = self.allowed(d)
        return d

    def catalog(self, q: str | None = None) -> list[dict]:
        """Products consumers can use: the latest published version of each."""
        out = []
        for p in self.list(q=q):
            with self.svc.db.session() as s:
                v = s.scalars(select(DataProductVersion).where(DataProductVersion.product_id == p["id"],
                                                               DataProductVersion.status.in_(["published", "active"]))
                              .order_by(desc(DataProductVersion.id)).limit(1)).first()
                if v is None:
                    continue
                spec, ver, rev = v.spec, v.version, v.model_revision
            out.append({"id": p["id"], "name": p["name"], "domain": p["domain"], "owner": p["owner"], "steward": p["steward"],
                        "status": p["status"], "version": ver, "model_id": p["model_id"], "model_revision": rev,
                        "purpose": spec.get("purpose", ""), "metrics": spec.get("metrics", []), "datasets": spec.get("datasets", []),
                        "consumers": spec.get("consumers", []), "tags": spec.get("tags", []), "freshness": spec.get("freshness")})
        return out

    # ------------------------------------------------------------------ model helpers
    def _model_doc(self, model_id: str, revision: str | None = None) -> dict:
        try:
            return json.loads(registry.document(self.svc, model_id, revision, "json"))
        except registry.RegistryError as exc:
            raise ProductError(str(exc)) from None

    def contract(self, p: dict, *, revision: str | None = None) -> dict:
        try:
            doc = self._model_doc(p["model_id"], revision)
        except ProductError as exc:
            return {"yaml": "", "errors": [str(exc)], "valid": False}
        c = contracts.build(p, p["spec"], doc, revision=revision, version=p["version"])
        errors = contracts.validate(c)
        return {"yaml": contracts.to_yaml(c), "json": c, "errors": errors, "valid": not errors}

    def checks(self, p: dict) -> list[dict]:
        spec = p["spec"]
        out = [
            {"id": "datasets", "label": "Datasets selected", "ok": bool(spec.get("datasets"))},
            {"id": "metrics", "label": "At least one approved metric", "ok": bool(spec.get("metrics"))},
            {"id": "owner", "label": "Owner and steward named", "ok": bool(p["owner"] and p["steward"])},
            {"id": "purpose", "label": "Purpose described", "ok": bool((spec.get("purpose") or "").strip())},
            {"id": "freshness", "label": "Freshness target set", "ok": bool((spec.get("freshness") or {}).get("value"))},
            {"id": "access", "label": "Access requirements stated", "ok": bool(spec.get("access"))},
            {"id": "contract", "label": "ODCS contract valid", "ok": p.get("contract", {}).get("valid", False)},
        ]
        return out

    def allowed(self, p: dict) -> list[str]:
        i = LIFECYCLE.index(p["status"])
        nxt = [LIFECYCLE[i + 1]] if i + 1 < len(LIFECYCLE) - 1 else []
        if p["status"] in ("published", "active"):
            nxt.append("deprecated")
        if p["status"] in ("discovery", "review", "approved"):
            nxt.append("draft")
        return nxt

    # ------------------------------------------------------------------ write
    def create(self, ident: Identity, body: dict) -> dict:
        pid = body.get("id", "")
        if not PRODUCT_ID.match(pid):
            raise ProductError("product id: lower case letters, digits and hyphens (2–63), starting with a letter")
        doc = self._model_doc(body["model_id"])
        names = {d["name"] for d in doc.get("datasets", [])}
        datasets = [d for d in body.get("datasets", []) if d in names] or sorted(names)
        metric_names = {m["name"] for m in doc.get("metrics", [])}
        default_metrics = [m["name"] for m in doc.get("metrics", [])
                           if json.loads(m["custom_extensions"][0]["data"]).get("dataset", "").split(".")[-1] in datasets] if doc.get("metrics") else []
        spec = {"purpose": body.get("purpose", ""), "datasets": datasets,
                "metrics": [m for m in body.get("metrics", []) if m in metric_names] or default_metrics,
                "business_rules": [], "quality": [], "freshness": {"value": None, "unit": "h"}, "access": [],
                "consumers": ["ai_agents", "bi_dashboards"], "tags": body.get("tags", []), "materialization": {"mode": "none"}}
        with self.svc.db.session() as s:
            if s.get(DataProduct, pid):
                raise ProductError(f"a data product {pid!r} already exists")
            s.add(DataProduct(id=pid, name=body.get("name") or pid, domain=body.get("domain", ""), owner=body.get("owner", ""),
                              steward=body.get("steward", ""), status="draft", model_id=body["model_id"], version=1, spec=spec,
                              created_by=ident.username))
            s.add(LifecycleEvent(product_id=pid, from_status="", to_status="draft", actor=ident.username, note="created"))
        self.svc.audit.record(ident.username, "product.create", target=pid, details={"model": body["model_id"], "datasets": len(datasets)})
        return self.get(pid)

    def from_answer(self, ident: Identity, trace_id: str) -> dict:
        """A draft data product prefilled from an answered question: the model, its metrics and the
        datasets the answer used, the question as purpose and example, and starter quality rules."""
        import hashlib
        import re as _re

        from semantic_forge.db import QueryTrace
        with self.svc.db.session() as s:
            t = s.get(QueryTrace, trace_id)
            if not t or (t.actor != ident.username and not ident.has(Role.REVIEWER)):
                raise ProductError("no such answer")
            if t.status != "answered" or not t.model_id:
                raise ProductError("only an answered question can become a data product")
            question, model, plan = t.question, t.model_id, dict(t.plan or {})
        doc = self._model_doc(model)
        fact_of = {m["name"]: json.loads(m["custom_extensions"][0]["data"]).get("dataset", "").split(".")[-1]
                   for m in doc.get("metrics", []) if m.get("custom_extensions")}
        metrics = [m for m in plan.get("metrics", []) if m in fact_of]
        dim_refs = [d.split(".") for d in plan.get("dimensions") or []]
        datasets = list(dict.fromkeys([fact_of[m] for m in metrics] + [d[-2] for d in dim_refs if len(d) >= 3]
                                      + [f["column"].split(".")[-2] for f in plan.get("filters") or [] if f.get("column", "").count(".") >= 2]))
        words = _re.findall(r"[a-z0-9]+", " ".join(m.replace("_", " ") for m in metrics).lower())[:5]
        base = "-".join(words) or "answer"
        pid = f"{base[:48].strip('-')}-{hashlib.sha256(question.encode()).hexdigest()[:4]}"
        while True:
            with self.svc.db.session() as s:
                if not s.get(DataProduct, pid):
                    break
            pid = f"{pid[:56]}-{hashlib.sha256(pid.encode()).hexdigest()[:3]}"
        from semantic_forge.services.ask import AskService
        missing = AskService._not_applied(plan)
        # a partly answered question is named after what was answered, never after words the plan ignored
        name = (AskService._interpretation(plan, {}).replace(", all records, all time", "") if missing
                else question.strip().rstrip("?"))
        name = (name[:1].upper() + name[1:])[:120]
        self.create(ident, {"id": pid, "name": name, "model_id": model, "datasets": datasets, "metrics": metrics,
                                      "purpose": f"Answers \u201c{question.strip()}\u201d and related questions, from approved semantics.",
                                      "owner": ident.username, "tags": ["from-ask"]})
        quality = [{"dataset": d[-2], "field": d[-1], "rule": "not_null", "description": f"{d[-1]} is always present"} for d in dim_refs if len(d) >= 3]
        quality += [{"dataset": ds, "field": "", "rule": "row_count_min", "value": "1", "description": f"{ds} is not empty"} for ds in datasets[:1]]
        with self.svc.db.session() as s:
            p = s.get(DataProduct, pid)
            spec = dict(p.spec)
            spec.update(quality=quality, example_questions=[question.strip()], filters=plan.get("filters") or [])
            if missing:
                spec["limitations"] = "Built from a partly answered question. Not applied: " + "; ".join(missing) + "."
            p.spec = spec
        self.svc.audit.record(ident.username, "product.from_answer", target=pid, details={"trace": trace_id})
        return self.get(pid) | {"created_from": trace_id}

    def update(self, ident: Identity, pid: str, row_version: int, changes: dict) -> dict:
        with self.svc.db.session() as s:
            p = s.get(DataProduct, pid)
            if not p:
                raise ProductError(f"no data product {pid!r}")
            if p.row_version != row_version:
                raise ProductConflict("the product changed since you loaded it; reload and try again")
            if p.status not in EDITABLE_STATES:
                raise ProductError(f"a {p.status} product is read-only; start a new version to change it")
            for k in ("name", "domain", "owner", "steward"):
                if k in changes:
                    setattr(p, k, str(changes[k])[:200])
            if "spec" in changes:
                spec = dict(p.spec or {})
                spec.update(_clean_spec(changes["spec"]))
                p.spec = spec
            p.row_version += 1
            p.updated_at = utcnow()
        self.svc.audit.record(ident.username, "product.update", target=pid, details={"fields": sorted(changes)})
        return self.get(pid)

    def transition(self, ident: Identity, pid: str, row_version: int, to: str, note: str = "") -> dict:
        p = self.get(pid)
        if p["row_version"] != row_version:
            raise ProductConflict("the product changed since you loaded it; reload and try again")
        if to not in p["next"]:
            raise ProductError(f"a {p['status']} product cannot move to {to}; allowed: {', '.join(p['next']) or 'none'}")
        failed = [c["label"] for c in p["checks"] if not c["ok"]]
        if to in ("approved", "published", "active") and not ident.has(Role.REVIEWER):
            raise PermissionError(f"moving a product to {to} needs the reviewer role")
        if to in ("review", "approved", "published") and failed and to != "review":
            raise ProductError("not ready: " + "; ".join(failed))
        if to == "review" and not p["spec"].get("datasets"):
            raise ProductError("select at least one dataset before review")
        if to == "approved" and self.svc.config.policy("policy.review.separation_of_duties") and ident.username == p["created_by"]:
            raise ProductError("the policy requires an approver who did not create the product")
        revision = None
        contract_yaml = None
        if to == "published":
            info = registry.revisions(self.svc, p["model_id"])
            revision = info["active"]
            if not revision:
                raise ProductError("the semantic model has no active revision")
            c = self.contract(p | {"status": "published"}, revision=revision)
            if not c["valid"]:
                raise ProductError("contract invalid: " + "; ".join(c["errors"][:5]))
            contract_yaml = c["yaml"]
        with self.svc.db.session() as s:
            row = s.get(DataProduct, pid)
            frm = row.status
            if to == "draft" and frm in ("published", "active"):
                raise ProductError("use 'new version' to change a published product")
            row.status = to
            row.row_version += 1
            if to == "published":
                spec = dict(row.spec or {})
                spec["pinned_revision"] = revision
                row.spec = spec
                s.add(DataProductVersion(product_id=pid, version=row.version, status="published", spec=spec, contract=contract_yaml,
                                         model_revision=revision, note=note or None, created_by=ident.username))
            if to in ("active", "deprecated"):
                v = s.scalars(select(DataProductVersion).where(DataProductVersion.product_id == pid).order_by(desc(DataProductVersion.id)).limit(1)).first()
                if v is not None:
                    v.status = to
            s.add(LifecycleEvent(product_id=pid, from_status=frm, to_status=to, actor=ident.username, note=note or None))
        self.svc.audit.record(ident.username, "product.transition", target=pid, details={"from": p["status"], "to": to, "revision": revision})
        return self.get(pid)

    def new_version(self, ident: Identity, pid: str, row_version: int) -> dict:
        with self.svc.db.session() as s:
            p = s.get(DataProduct, pid)
            if p.row_version != row_version:
                raise ProductConflict("the product changed since you loaded it; reload and try again")
            if p.status not in ("published", "active", "deprecated"):
                raise ProductError("only a published product starts a new version; edit this one directly")
            frm = p.status
            p.version += 1
            p.status = "draft"
            p.row_version += 1
            s.add(LifecycleEvent(product_id=pid, from_status=frm, to_status="draft", actor=ident.username, note=f"version {p.version} started"))
        self.svc.audit.record(ident.username, "product.new_version", target=pid)
        return self.get(pid)

    def clone(self, ident: Identity, pid: str, new_id: str, name: str) -> dict:
        src = self.get(pid)
        out = self.create(ident, {"id": new_id, "name": name or f"{src['name']} (copy)", "model_id": src["model_id"], "domain": src["domain"],
                                  "owner": src["owner"], "steward": src["steward"], "datasets": src["spec"].get("datasets", []),
                                  "metrics": src["spec"].get("metrics", []), "purpose": src["spec"].get("purpose", "")})
        return self.update(ident, new_id, out["row_version"], {"spec": {k: v for k, v in src["spec"].items() if k != "pinned_revision"}})

    def compare(self, pid: str, a: int, b: int) -> dict:
        with self.svc.db.session() as s:
            va = s.scalars(select(DataProductVersion).where(DataProductVersion.product_id == pid, DataProductVersion.version == a)).first()
            vb = s.scalars(select(DataProductVersion).where(DataProductVersion.product_id == pid, DataProductVersion.version == b)).first()
            if not va or not vb:
                raise ProductError("both versions must have been published")
            ca, cb, ra, rb = va.contract, vb.contract, va.model_revision, vb.model_revision
            sa, sb = va.spec, vb.spec
        lines = list(difflib.unified_diff(_stable(ca).splitlines(), _stable(cb).splitlines(), f"v{a}", f"v{b}", lineterm="", n=2))
        spec_changes = {k: [sa.get(k), sb.get(k)] for k in sorted(set(sa) | set(sb)) if sa.get(k) != sb.get(k) and k != "pinned_revision"}
        return {"a": a, "b": b, "model_revisions": [ra, rb], "spec_changes": spec_changes, "contract_diff": "\n".join(lines)}

    def materialization_preview(self, pid: str) -> dict:
        """The CREATE VIEW Semantic Forge would propose for a curated view (not executed: creating
        objects in the lakehouse is a governed change made by the data platform team)."""
        p = self.get(pid)
        spec = p["spec"]
        mat = spec.get("materialization") or {}
        if mat.get("mode") != "view" or not spec.get("metrics"):
            return {"enabled": False, "sql": None}
        dims = mat.get("dimensions") or []
        from helios_semantic import HeliosError
        h = self.svc.helios.facade()
        try:
            compiled = h.compile(spec["metrics"], dims, model=p["model_id"])
            sql = re.sub(r"\s*LIMIT \d+\s*$", "", compiled.sql)
        except HeliosError as exc:
            return {"enabled": True, "sql": None, "error": exc.message}
        name = mat.get("name") or f"dp_{p['id'].replace('-', '_')}"
        return {"enabled": True, "sql": f"-- proposed; review and run with your platform's change process\nCREATE VIEW {name} AS\n{sql}"}


def _stable(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.startswith("contractCreatedTs"))


def _clean_spec(spec: dict) -> dict:
    out: dict[str, Any] = {}
    for k in ("purpose", "usage", "limitations"):
        if k in spec:
            out[k] = str(spec[k])[:4000]
    for k in ("datasets", "metrics", "tags"):
        if k in spec:
            out[k] = [str(x)[:200] for x in spec[k]][:500]
    if "consumers" in spec:
        out["consumers"] = [c for c in spec["consumers"] if c in CONSUMERS]
    if "business_rules" in spec:
        out["business_rules"] = [str(x)[:1000] for x in spec["business_rules"]][:100]
    if "quality" in spec:
        out["quality"] = [{k: str(q.get(k, ""))[:500] for k in ("dataset", "field", "rule", "value", "description")}
                          for q in spec["quality"] if q.get("rule") in ("not_null", "unique", "row_count_min", "valid_values")][:200]
    if "freshness" in spec:
        f = spec["freshness"] or {}
        out["freshness"] = {"value": int(f["value"]) if str(f.get("value") or "").isdigit() else None,
                            "unit": f.get("unit") if f.get("unit") in ("m", "h", "d") else "h"}
    if "retention_days" in spec:
        out["retention_days"] = int(spec["retention_days"]) if str(spec["retention_days"]).isdigit() else None
    if "access" in spec:
        out["access"] = [{"role": str(a.get("role", ""))[:200], "access": a.get("access") if a.get("access") in ("read", "write") else "read",
                          "description": str(a.get("description", ""))[:500]} for a in spec["access"] if a.get("role")][:50]
    if "materialization" in spec:
        m = spec["materialization"] or {}
        out["materialization"] = {"mode": m.get("mode") if m.get("mode") in ("none", "view") else "none",
                                  "name": re.sub(r"[^a-z0-9_]", "", str(m.get("name", "")).lower())[:120] or None,
                                  "dimensions": [str(d)[:200] for d in m.get("dimensions", [])][:20]}
    return out
