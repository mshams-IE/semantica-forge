"""Governance and trust: evaluations, schema drift, data quality, traces, approvals, coverage, retention.

Every check runs as the person who starts it, through ``governed_sql`` (Helios's data policy).
Results are stored as ``GovernanceCheck`` rows so trends survive restarts.
"""
from __future__ import annotations

import json
import re
import secrets
import time
from datetime import timedelta
from decimal import Decimal
from typing import Any

import yaml
from sqlalchemy import delete, desc, func, select

from semantic_forge.db import AuditEvent, GovernanceCheck, QueryTrace, utcnow
from semantic_forge.security.identity import Identity
from semantic_forge.services import governed_sql
from semantic_forge.services.governed_sql import PLAIN, TABLE, GovernedSQLDenied

APPROVAL_PREFIXES = ("review.", "discovery.published", "registry.", "product.", "ontology.version.", "token.", "config.", "roles.", "demo.install")

BASELINE_SYSTEM = (
    "You write one DuckDB SQL SELECT statement that answers the question from the listed tables. Use only the tables and "
    "columns listed. Reply as JSON {\"sql\": \"...\"}. No explanations.")


_NUM = re.compile(r"^-?\d+(\.\d+)?$")


def _norm(v: Any) -> Any:
    if isinstance(v, Decimal | float):
        return round(float(v), 2)
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, str) and _NUM.match(v.strip()):
        return round(float(v), 2)      # Ask serialises decimals as strings
    return None if v is None else str(v)


def compare(ref_cols: list[str], ref_rows: list[list], cols: list[str], rows: list[list | dict]) -> dict:
    """Same answer = the same multiset of rows, matching columns by name where possible
    (case-insensitive), otherwise by the sorted multiset of numeric values."""
    if rows and isinstance(rows[0], dict):
        rows = [[r.get(c) for c in cols] for r in rows]
    lc = [c.lower() for c in cols]
    shared = [c for c in (x.lower() for x in ref_cols) if c in lc]
    if len(shared) == len(ref_cols):
        ri = [[_norm(r[i]) for i in range(len(ref_cols))] for r in ref_rows]
        ci = [[_norm(r[lc.index(c.lower())]) for c in ref_cols] for r in rows]
        how = "rows matched by column name"
    else:
        ri = [sorted(x for x in (_norm(v) for v in r) if isinstance(x, int | float)) for r in ref_rows]
        ci = [sorted(x for x in (_norm(v) for v in r) if isinstance(x, int | float)) for r in rows]
        how = "numeric values compared (column names differ)"
    key = lambda r: json.dumps(r, default=str)  # noqa: E731
    a, b = sorted(map(key, ri)), sorted(map(key, ci))
    return {"match": a == b, "how": how, "reference_rows": len(ref_rows), "rows": len(rows),
            "overlap": len(set(a) & set(b))}


class GovernanceService:
    def __init__(self, svc):  # noqa: ANN001
        self.svc = svc

    # ------------------------------------------------------------------ storage
    def _save(self, ident: Identity, kind: str, target: str, revision: str | None, status: str, summary: dict, results: list) -> dict:
        cid = f"{kind[:4]}-{secrets.token_hex(6)}"
        with self.svc.db.session() as s:
            s.add(GovernanceCheck(id=cid, kind=kind, target=target, revision=revision, status=status, summary=summary,
                                  results=results, created_by=ident.username))
        self.svc.audit.record(ident.username, f"governance.{kind}", target=target, outcome="ok" if status != "error" else "error",
                              details={"check": cid, "status": status, **{k: v for k, v in summary.items() if isinstance(v, int | float | str)}})
        return self.get(cid)

    def get(self, cid: str) -> dict:
        with self.svc.db.session() as s:
            c = s.get(GovernanceCheck, cid)
            if not c:
                raise KeyError(cid)
            return self._dict(c, full=True)

    @staticmethod
    def _dict(c: GovernanceCheck, full: bool = False) -> dict:
        d = {"id": c.id, "kind": c.kind, "target": c.target, "revision": c.revision, "status": c.status, "summary": c.summary,
             "created_by": c.created_by, "created_at": c.created_at.isoformat()}
        if full:
            d["results"] = c.results
        return d

    def history(self, kind: str | None = None, target: str | None = None, limit: int = 50) -> list[dict]:
        with self.svc.db.session() as s:
            q = select(GovernanceCheck).order_by(desc(GovernanceCheck.created_at)).limit(min(limit, 500))
            if kind:
                q = q.where(GovernanceCheck.kind == kind)
            if target:
                q = q.where(GovernanceCheck.target == target)
            return [self._dict(c) for c in s.scalars(q)]

    # ------------------------------------------------------------------ helpers
    def _model(self, model_id: str) -> dict | None:
        from semantic_forge.services.ontology import OntologyService
        return OntologyService(self.svc)._model_doc(model_id)

    def _revision(self, model_id: str) -> str | None:
        from semantic_forge.services import registry
        try:
            return registry.revisions(self.svc, model_id)["active"]
        except Exception:  # noqa: BLE001
            return None

    def _suite_files(self) -> list:
        # the shipped reference suites describe the synthetic packs, so they belong to the Demo workspace
        return sorted(self.svc.app.demo_dir.glob("*-suite.json")) if self.svc.workspace == "demo" else []

    def suites(self) -> list[dict]:
        out = []
        for f in self._suite_files():
            d = json.loads(f.read_text())
            out.append({"id": d["id"], "model_id": d["model_id"], "description": d.get("description", ""), "questions": len(d["questions"]),
                        "file": f.name})
        return out

    def _suite(self, suite_id: str) -> dict:
        for f in self._suite_files():
            d = json.loads(f.read_text())
            if d["id"] == suite_id:
                return d
        raise KeyError(f"no reference suite {suite_id!r}")

    # ------------------------------------------------------------------ evaluation
    def evaluate(self, ident: Identity, suite_id: str, baseline: bool = True, progress=None) -> dict:  # noqa: ANN001
        """Grounded (Ask over approved semantics) vs. baseline (LLM writes SQL from raw schema) against the reference SQL."""
        from semantic_forge.services.ask import AskService
        from semantic_forge.services.discovery import DiscoveryService
        suite = self._suite(suite_id)
        model_id = suite["model_id"]
        model = self._model(model_id) or {}
        datasets = [d["name"] for d in model.get("datasets", [])]
        disc = DiscoveryService(self.svc)
        llm = disc.llm() if disc.llm_ready() else None
        schema_text = "\n".join(f"{d.get('source') or d.get('table')}({', '.join(f['name'] for f in d.get('fields', []))})" for d in model.get("datasets", []))
        results = []
        for i, q in enumerate(suite["questions"]):
            if progress:
                progress(i / max(1, len(suite["questions"])), f"{q['id']}: {q['question'][:60]}")
            row: dict[str, Any] = {"id": q["id"], "question": q["question"], "grounding": q.get("grounding", [])}
            try:
                rcols, rrows = governed_sql.run(self.svc, ident, model_id, governed_sql.tables_in(q["reference_sql"]), q["reference_sql"], 5000)
                row["reference"] = {"rows": len(rrows)}
            except GovernedSQLDenied as exc:
                row.update(grounded={"status": "denied", "detail": str(exc)}, baseline={"status": "denied"})
                results.append(row)
                continue
            t = time.monotonic()
            a = AskService(self.svc).ask(ident, q["question"], model=model_id, channel="evaluation",
                                         limit=int(self.svc.config.policy("policy.query.row_limit")))   # compare complete results
            g = {"status": a["status"], "ms": int((time.monotonic() - t) * 1000), "planner": a.get("planner"), "trace": a.get("trace_id"),
                 "metrics": (a.get("plan") or {}).get("metrics"), "grounded_on": sorted(set((a.get("plan") or {}).get("metrics") or []) & set(q.get("grounding", [])))}
            if a["status"] == "answered":
                g |= compare(rcols, rrows, a["columns"], a["rows"])
                g["status"] = "correct" if g["match"] else "different"
            row["grounded"] = g
            if not baseline:
                row["baseline"] = {"status": "skipped"}
            elif llm is None:
                row["baseline"] = {"status": "not_run", "detail": "no LLM configured: the baseline needs a model to write SQL"}
            else:
                row["baseline"] = self._baseline(ident, llm, model_id, datasets, schema_text, q["question"], rcols, rrows)
            results.append(row)
        n = len(results)
        g_ok = sum(1 for r in results if r["grounded"]["status"] == "correct")
        g_refused = sum(1 for r in results if r["grounded"]["status"] == "refused")
        b_run = [r for r in results if r["baseline"]["status"] not in ("not_run", "skipped", "denied")]
        b_ok = sum(1 for r in b_run if r["baseline"]["status"] == "correct")
        summary = {"questions": n, "grounded_correct": g_ok, "grounded_refused": g_refused,
                   "grounded_wrong": n - g_ok - g_refused, "grounded_accuracy": round(g_ok / n, 3) if n else 0,
                   "baseline_run": len(b_run), "baseline_correct": b_ok, "baseline_accuracy": round(b_ok / len(b_run), 3) if b_run else None,
                   "planner": "llm" if llm else "deterministic", "model": model_id}
        status = "passed" if g_ok == n else "warning" if (n - g_ok - g_refused) == 0 else "failed"
        return self._save(ident, "evaluation", suite_id, self._revision(model_id), status, summary, results)

    def _baseline(self, ident, llm, model_id, datasets, schema_text, question, rcols, rrows) -> dict:  # noqa: ANN001
        t = time.monotonic()
        try:
            out = llm.complete_json(BASELINE_SYSTEM, f"Tables:\n{schema_text}\n\nQuestion: {question}")
            sql = str((out or {}).get("sql") or "").strip().rstrip(";")
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "detail": f"LLM call failed: {type(exc).__name__}"}
        why = governed_sql.read_only(sql) if sql else "no SQL returned"
        if why:
            return {"status": "rejected", "detail": why, "sql": sql[:2000]}
        used = governed_sql.tables_in(sql)
        unknown = [u for u in used if u not in datasets]
        if unknown:
            return {"status": "rejected", "detail": f"tables outside the model: {unknown}", "sql": sql[:2000]}
        try:
            cols, rows = governed_sql.run(self.svc, ident, model_id, used, sql, 5000)
        except GovernedSQLDenied as exc:
            return {"status": "denied", "detail": str(exc), "sql": sql[:2000]}
        except Exception as exc:  # noqa: BLE001 - invalid SQL from the model is a result, not a crash
            return {"status": "error", "detail": f"{type(exc).__name__}: {str(exc)[:200]}", "sql": sql[:2000]}
        c = compare(rcols, rrows, cols, rows)
        return c | {"status": "correct" if c["match"] else "different", "sql": sql[:2000], "ms": int((time.monotonic() - t) * 1000)}

    # ------------------------------------------------------------------ drift
    def drift(self, ident: Identity, model_id: str) -> dict:
        model = self._model(model_id)
        if model is None:
            raise KeyError(f"model {model_id!r} is not published")
        results, breaking, additions = [], 0, 0
        for d in model.get("datasets", []):
            table = d.get("source") or d.get("table") or ""
            if not TABLE.match(table):
                results.append({"dataset": d["name"], "status": "skipped", "detail": "not a plain table reference"})
                continue
            try:
                cols, _ = governed_sql.run(self.svc, ident, model_id, [d["name"]], f"SELECT * FROM {table} LIMIT 0", 1)  # noqa: S608
            except GovernedSQLDenied as exc:
                results.append({"dataset": d["name"], "table": table, "status": "denied", "detail": str(exc)})
                continue
            except Exception as exc:  # noqa: BLE001 - a missing table is drift
                results.append({"dataset": d["name"], "table": table, "status": "missing", "detail": f"{type(exc).__name__}: {str(exc)[:200]}"})
                breaking += 1
                continue
            live = {c.lower() for c in cols}
            expected = {f["name"].lower() for f in d.get("fields", [])}
            missing, new = sorted(expected - live), sorted(live - expected)
            breaking += bool(missing)
            additions += bool(new)
            results.append({"dataset": d["name"], "table": table, "status": "breaking" if missing else "additions" if new else "in_sync",
                            "missing": missing, "new": new, "fields": len(expected)})
        status = "failed" if breaking else "warning" if additions else "passed"
        return self._save(ident, "drift", model_id, self._revision(model_id), status,
                          {"datasets": len(results), "breaking": breaking, "additions": additions}, results)

    # ------------------------------------------------------------------ quality
    def quality(self, ident: Identity, product_id: str) -> dict:
        from semantic_forge.services.products import ProductService
        p = ProductService(self.svc).get(product_id)
        model = self._model(p["model_id"]) or {}
        tables = {d["name"]: d.get("source") or d.get("table") for d in model.get("datasets", [])}
        results = []
        for r in p["spec"].get("quality", []):
            ds, field, rule, value = r.get("dataset"), r.get("field") or "", r.get("rule"), r.get("value")
            table = tables.get(ds)
            item = {"dataset": ds, "field": field or None, "rule": rule, "value": value, "description": r.get("description")}
            if not table or not TABLE.match(table) or (field and not PLAIN.match(field)):
                results.append(item | {"status": "error", "detail": "dataset or field not in the model"})
                continue
            if rule == "row_count_min":
                sql, ok = f"SELECT count(*) FROM {table}", lambda n, v=value: n >= int(v or 1)  # noqa: S608
            elif rule == "not_null":
                sql, ok = f"SELECT count(*) FROM {table} WHERE {field} IS NULL", lambda n: n == 0  # noqa: S608
            elif rule == "unique":
                sql, ok = f"SELECT count({field}) - count(DISTINCT {field}) FROM {table}", lambda n: n == 0  # noqa: S608
            elif rule == "valid_values":
                vals = [v.strip() for v in str(value or "").split(",") if v.strip()]
                lit = ", ".join("'" + v.replace("'", "''") + "'" for v in vals)
                sql, ok = f"SELECT count(*) FROM {table} WHERE {field} IS NOT NULL AND CAST({field} AS VARCHAR) NOT IN ({lit})", lambda n: n == 0  # noqa: S608
            else:
                results.append(item | {"status": "skipped", "detail": "unknown rule"})
                continue
            try:
                _, rows = governed_sql.run(self.svc, ident, p["model_id"], [ds], sql, 1)
                measured = int(rows[0][0] or 0)
                results.append(item | {"status": "passed" if ok(measured) else "failed", "measured": measured, "sql": sql})
            except GovernedSQLDenied as exc:
                results.append(item | {"status": "denied", "detail": str(exc)})
            except Exception as exc:  # noqa: BLE001
                results.append(item | {"status": "error", "detail": f"{type(exc).__name__}: {str(exc)[:200]}", "sql": sql})
        failed = sum(r["status"] in ("failed", "error") for r in results)
        passed = sum(r["status"] == "passed" for r in results)
        status = "warning" if not results else "failed" if failed else "passed"
        return self._save(ident, "quality", product_id, p["spec"].get("pinned_revision") or self._revision(p["model_id"]), status,
                          {"rules": len(results), "passed": passed, "failed": failed}, results)

    # ------------------------------------------------------------------ views
    def traces(self, status: str | None = None, channel: str | None = None, limit: int = 200) -> dict:
        with self.svc.db.session() as s:
            q = select(QueryTrace).order_by(desc(QueryTrace.at)).limit(min(limit, 1000))
            if status:
                q = q.where(QueryTrace.status == status)
            if channel:
                q = q.where(QueryTrace.channel == channel)
            rows = [{"id": t.id, "actor": t.actor, "channel": t.channel, "question": t.question, "model": t.model_id, "status": t.status,
                     "planner": t.planner, "rows": t.row_count, "ms": t.duration_ms, "at": t.at.isoformat()} for t in s.scalars(q)]
            stats = {k: v for k, v in s.execute(select(QueryTrace.status, func.count()).group_by(QueryTrace.status)).all()}
            by_channel = {k: v for k, v in s.execute(select(QueryTrace.channel, func.count()).group_by(QueryTrace.channel)).all()}
        return {"traces": rows, "by_status": stats, "by_channel": by_channel}

    def approvals(self, limit: int = 300) -> list[dict]:
        with self.svc.shared_db.session() as s:          # the audit trail is shared; read this workspace's part
            q = (select(AuditEvent).where(AuditEvent.workspace == self.svc.workspace)
                 .order_by(desc(AuditEvent.id)).limit(min(limit * 4, 4000)))
            out = []
            for e in s.scalars(q):
                if e.action.startswith(APPROVAL_PREFIXES):
                    out.append({"id": e.id, "at": e.at.isoformat(), "actor": e.actor, "action": e.action, "target": e.target,
                                "outcome": e.outcome, "details": e.details})
                if len(out) >= limit:
                    break
        return out

    def coverage(self) -> list[dict]:
        from semantic_forge.services.estate import published_models
        from semantic_forge.services.ontology import OntologyService
        from semantic_forge.services.products import ProductService
        onto = OntologyService(self.svc)
        products = ProductService(self.svc).list()
        out = []
        for m in published_models(self.svc.helios):
            if m.get("status") != "published":
                continue
            mid = m["id"]
            doc = self._model(mid) or {}
            ds = doc.get("datasets", [])
            fields = [f for d in ds for f in d.get("fields", [])]
            metrics = doc.get("metrics", [])
            act = onto.active(model_id=mid)
            mapped = set()
            if act and act.get("mapping_yaml"):
                mapped = {e.get("ossie_element") for e in (yaml.safe_load(act["mapping_yaml"]) or {}).get("entities", [])}
            prod = [p for p in products if p["model_id"] == mid]
            pct = lambda a, b: round(100 * a / b) if b else 0  # noqa: E731
            described = sum(bool(f.get("description")) for f in fields)
            out.append({"model": mid, "name": m.get("name", mid), "datasets": len(ds), "metrics": len(metrics),
                        "fields": len(fields), "described_fields": described,
                        "described_fields_pct": pct(sum(bool(f.get("description")) for f in fields), len(fields)),
                        "described_metrics_pct": pct(sum(bool(x.get("description")) for x in metrics), len(metrics)),
                        "ontology_mapped_pct": pct(len(mapped & {d["name"] for d in ds}), len(ds)),
                        "products": len(prod), "published_products": sum(p["status"] == "published" for p in prod),
                        "ontology": f"{act['ontology']} {act['version']}" if act else None})
        return out

    def overview(self) -> dict:
        latest = {}
        for kind in ("evaluation", "drift", "quality"):
            latest[kind] = self.history(kind, limit=20)
        from semantic_forge.services.estate import semantic_coverage
        cov = self.coverage()
        return {"latest": latest, "coverage": cov, "suites": self.suites(),
                "semantic_coverage": semantic_coverage(sum(c["described_fields"] for c in cov), sum(c["fields"] for c in cov)),
                "retention_days": int(self.svc.config.policy("policy.audit.retention_days"))}

    # ------------------------------------------------------------------ retention
    def prune(self, actor: str = "system") -> dict:
        days = int(self.svc.config.policy("policy.audit.retention_days"))
        cutoff = utcnow() - timedelta(days=days)
        with self.svc.shared_db.session() as s:
            a = s.execute(delete(AuditEvent).where(AuditEvent.at < cutoff, AuditEvent.workspace == self.svc.workspace)).rowcount
        with self.svc.db.session() as s:
            t = s.execute(delete(QueryTrace).where(QueryTrace.at < cutoff)).rowcount
            g = s.execute(delete(GovernanceCheck).where(GovernanceCheck.created_at < cutoff)).rowcount
        out = {"retention_days": days, "cutoff": cutoff.isoformat(), "audit_events": a, "traces": t, "checks": g}
        self.svc.audit.record(actor, "governance.retention", details=out)
        return out
