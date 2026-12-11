"""Human-in-the-loop review on Helios's own review and publication APIs.

Semantic Forge adds, around Helios's ``Proposals``:
* evidence per element (statistics, overlap, alternatives) and a risk assessment that
  decides which elements need an explicit decision whatever their confidence;
* optimistic concurrency (a review version) so two reviewers can't overwrite each other;
* a decision history with who and when;
* targeted regeneration of a dataset's descriptions with the reviewer's business context;
* policy checks before publishing (separation of duties).
"""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import select

from semantic_forge.db import DiscoveryRun, ReviewDecision, utcnow
from semantic_forge.security.identity import Identity

log = logging.getLogger(__name__)

SENSITIVE = re.compile(r"(^|_)(e?mail|phone|mobile|ssn|social|passport|salary|wage|dob|birth|address|iban|account|card|"
                       r"tax_?id|national|gender|religion|ethnic|health|diagnos)(_|$)", re.I)
EDITABLE = {"datasets": {"name", "kind", "description"}, "fields": {"name", "role", "description"},
            "relationships": set(), "metrics": {"name", "expression", "description"},
            "glossary_terms": {"name", "definition"}}


class ReviewConflict(RuntimeError):
    def __init__(self, current: int):
        super().__init__(f"the review changed since you loaded it (now version {current}); reload and try again")
        self.current = current


class ReviewError(ValueError):
    pass


class ReviewService:
    def __init__(self, svc):  # noqa: ANN001
        self.svc = svc

    # ------------------------------------------------------------------ helios
    def _proposer(self):  # noqa: ANN202
        from helios_model import Proposer
        return Proposer(self.svc.helios.settings)

    def _load(self, run_id: str):  # noqa: ANN202
        from helios_model.discovery import DiscoveryError
        try:
            return self._proposer().load(run_id)
        except DiscoveryError as exc:
            raise ReviewError(str(exc)) from None

    def _run(self, run_id: str) -> DiscoveryRun:
        with self.svc.db.session() as s:
            r = s.get(DiscoveryRun, run_id)
            if not r:
                raise ReviewError(f"no discovery run {run_id!r}")
            s.expunge(r)
            return r

    # ------------------------------------------------------------------ read
    def state(self, run_id: str) -> dict[str, Any]:
        run = self._run(run_id)
        props = self._load(run_id)
        runs = self._proposer().runs
        profile = runs.load(run_id, "profile") or {}
        harvest = runs.load(run_id, "harvest") or {}
        policy = self.svc.config.policy
        threshold = float(policy("policy.review.auto_accept_threshold"))
        explicit = set(policy("policy.review.explicit_sections") or [])
        history = self._history(run_id)
        cols = {f"{t['database']}.{t['table']}": {c["name"].lower(): c for c in t["columns"]} for t in harvest.get("tables", [])}
        all_rels = profile.get("relationships", []) + profile.get("suggested_relationships", []) + profile.get("rejected_candidates", [])
        items = []
        for p in [*props.datasets, *props.fields, *props.relationships, *props.metrics, *props.glossary_terms]:
            el = dict(p.element)
            evidence, risks = self._evidence(p, el, profile, cols, all_rels, props)
            need_explicit = _needs_explicit(p.section, risks, explicit)
            items.append({
                "section": p.section, "id": p.id, "label": p.label, "confidence": p.confidence, "rationale": p.rationale,
                "decision": p.decision, "note": p.note, "overrides": dict(p.overrides), "element": el,
                "evidence": evidence, "risks": risks, "explicit": need_explicit,
                "bulk_eligible": p.decision == "pending" and not need_explicit and p.confidence >= threshold,
                "editable": sorted(EDITABLE[p.section]),
                "history": history.get((p.section, p.id), [])[-5:],
            })
        counts: dict[str, dict[str, int]] = {}
        for it in items:
            c = counts.setdefault(it["section"], {"accept": 0, "edit": 0, "reject": 0, "pending": 0})
            c[it["decision"]] = c.get(it["decision"], 0) + 1
        return {"run_id": run_id, "model_id": run.model_id, "version": run.review_version, "status": run.status,
                "published_revision": run.published_revision, "threshold": threshold, "llm": dict(props.llm),
                "counts": counts, "items": items,
                "pending_explicit": sum(1 for i in items if i["explicit"] and i["decision"] == "pending"),
                "editors": sorted({h["actor"] for v in history.values() for h in v if h["decision"] in ("edit", "regenerate")})}

    def _evidence(self, p, el: dict, profile: dict, cols: dict, all_rels: list, props) -> tuple[dict, list[str]]:  # noqa: ANN001
        ev: dict[str, Any] = {}
        risks: list[str] = []
        if p.confidence < 0.6:
            risks.append("low_confidence")
        if p.section == "fields":
            stats = profile.get("tables", {}).get(p.table, {}).get("stats", {})
            s = stats.get("columns", {}).get(p.column, {})
            ev = {k: s.get(k) for k in ("type", "null_rate", "ndv", "ndv_exact", "min", "max")} | {"rows": stats.get("row_count")}
            if SENSITIVE.search(p.column) or SENSITIVE.search(p.label or ""):
                risks.append("sensitive")
        elif p.section == "datasets":
            t = profile.get("tables", {}).get(p.table, {})
            ev = {"rows": t.get("stats", {}).get("row_count"), "primary_keys": t.get("primary_keys", []),
                  "fields": sum(1 for f in props.fields if f.table == p.table)}
        elif p.section == "relationships":
            ev = {k: el.get(k) for k in ("match_ratio", "distinct_values", "unmatched", "name_score", "to_rows", "source", "reason")}
            ev["scout"] = bool(el.get("scout"))
            frm = el.get("from"), el.get("from_column")
            alts = [{"to": f"{r['to']}.{r['to_column']}", "match_ratio": r.get("match_ratio"), "name_score": r.get("name_score")}
                    for r in all_rels if (r["from"], r["from_column"]) == frm and (r["to"], r["to_column"]) != (el.get("to"), el.get("to_column"))]
            ev["alternatives"] = alts[:5]
            ev["cardinality"] = _cardinality(el, profile)
            if el.get("source") in ("llm_confirmed", "llm_rejected") or not el.get("name_score"):
                risks.append("data_only_evidence")
            if (el.get("match_ratio") or 0) < 1.0:
                risks.append("orphan_keys")
            if alts:
                risks.append("ambiguous_target")
        elif p.section == "metrics":
            expr = el.get("expression") or ""
            known = cols.get(el.get("dataset"), {})
            refs = set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", re.sub(r"'[^']*'", "''", expr)))
            unknown_cols = sorted(r for r in refs if r.lower() not in known and r.upper() not in _SQL)
            ev = {"expression": expr, "dataset": el.get("dataset"), "source": el.get("source")}
            if unknown_cols:
                ev["unknown_references"] = unknown_cols
                risks.append("unknown_columns")
            risks.append("business_metric")
        elif p.section == "glossary_terms":
            ev = {"columns": el.get("columns", []), "definition": el.get("definition")}
        return ev, risks

    def _history(self, run_id: str) -> dict[tuple[str, str], list[dict]]:
        out: dict[tuple[str, str], list[dict]] = {}
        with self.svc.db.session() as s:
            for d in s.scalars(select(ReviewDecision).where(ReviewDecision.run_id == run_id).order_by(ReviewDecision.id)):
                out.setdefault((d.section, d.element_id), []).append(
                    {"decision": d.decision, "actor": d.actor, "at": d.at.isoformat(), "note": d.note, "version": d.version})
        return out

    # ------------------------------------------------------------------ write
    def decide(self, ident: Identity, run_id: str, version: int, decisions: list[dict]) -> dict:
        props = self._load(run_id)
        with self.svc.db.session() as s:
            run = s.get(DiscoveryRun, run_id)
            if run is None:
                raise ReviewError(f"no discovery run {run_id!r}")
            if run.review_version != version:
                raise ReviewConflict(run.review_version)
            if run.status == "published" and run.published_revision:
                pass  # a published run can be revised and published again as a new revision
            for d in decisions:
                section, eid, what = d["section"], d["id"], d["decision"]
                note = (d.get("note") or "")[:2000]
                try:
                    if what == "accept":
                        props.accept((section, eid), note=note)
                    elif what == "reject":
                        props.reject((section, eid), note=note)
                    elif what == "edit":
                        changes = {k: v for k, v in (d.get("overrides") or {}).items() if k in EDITABLE.get(section, set())}
                        if not changes:
                            raise ReviewError(f"nothing editable in {section} {eid!r}")
                        props.edit((section, eid), changes, note=note)
                    elif what == "clear":
                        props.clear((section, eid))
                    else:
                        raise ReviewError(f"unknown decision {what!r}")
                except KeyError:
                    raise ReviewError(f"run {run_id} has no {section} {eid!r}") from None
                except ValueError as exc:
                    raise ReviewError(f"{section} {eid!r}: {exc}") from None
                s.add(ReviewDecision(run_id=run_id, section=section, element_id=eid, decision=what, note=note or None,
                                     overrides=d.get("overrides") or {}, actor=ident.username, version=version + 1))
            self._proposer().save_review(props, self.svc.helios.caller(ident))
            run.review_version = version + 1
            run.updated_at = utcnow()
        self.svc.audit.record(ident.username, "review.decide", target=run_id,
                              details={"count": len(decisions), "decisions": sorted({d["decision"] for d in decisions})})
        return self.state(run_id)

    def bulk_accept(self, ident: Identity, run_id: str, version: int, threshold: float | None = None) -> dict:
        st = self.state(run_id)
        t = max(float(threshold if threshold is not None else st["threshold"]), 0.5)
        chosen = [{"section": i["section"], "id": i["id"], "decision": "accept", "note": f"bulk-accepted at confidence ≥ {t:.2f}"}
                  for i in st["items"] if i["decision"] == "pending" and not i["explicit"] and i["confidence"] >= t]
        if not chosen:
            return st
        return self.decide(ident, run_id, version, chosen)

    def regenerate(self, ident: Identity, run_id: str, version: int, table: str, context: str) -> dict:
        """Re-describe one dataset (and its fields) with the LLM, adding the reviewer's business
        context. Earlier decisions on that dataset and its fields are cleared."""
        from helios_model.propose import ModelProposer

        from semantic_forge.services.discovery import DiscoveryService
        disc = DiscoveryService(self.svc)
        runs = self._proposer().runs
        proposal, harvest, profile = runs.load(run_id, "propose"), runs.load(run_id, "harvest"), runs.load(run_id, "profile")
        if not proposal:
            raise ReviewError("nothing proposed yet")
        t = next((x for x in harvest["tables"] if f"{x['database']}.{x['table']}" == table), None)
        if t is None:
            raise ReviewError(f"run {run_id} did not harvest {table}")
        with self.svc.db.session() as s:
            run = s.get(DiscoveryRun, run_id)
            if run.review_version != version:
                raise ReviewConflict(run.review_version)
        llm = disc.llm(context=f"{context}\n(Objective: {self._run(run_id).objective})".strip())
        mp = ModelProposer(llm)
        new = mp.propose_table(t, profile.get("tables", {}).get(table, {}), profile.get("relationships", []), mp._terms_by_column(harvest))
        proposal["datasets"] = [new if d["table"] == table else d for d in proposal["datasets"]]
        runs.write(run_id, "propose", proposal)
        props = self._load(run_id)
        for p in [*props.datasets, *props.fields]:
            if getattr(p, "table", None) == table and p.decision != "pending":
                props.clear((p.section, p.id))
        self._proposer().save_review(props, self.svc.helios.caller(ident))
        with self.svc.db.session() as s:
            run = s.get(DiscoveryRun, run_id)
            run.review_version = version + 1
            s.add(ReviewDecision(run_id=run_id, section="datasets", element_id=table, decision="regenerate",
                                 note=context[:2000] or None, overrides={}, actor=ident.username, version=version + 1))
        self.svc.audit.record(ident.username, "review.regenerate", target=f"{run_id}:{table}")
        return self.state(run_id)

    def publish(self, ident: Identity, run_id: str, version: int) -> dict:
        from helios_model import Publisher
        from helios_model.discovery import ModelNotRegistered
        st = self.state(run_id)
        if st["version"] != version:
            raise ReviewConflict(st["version"])
        accepted = sum(c.get("accept", 0) + c.get("edit", 0) for c in st["counts"].values())
        if accepted == 0:
            raise ReviewError("nothing is accepted yet; accept or edit at least one dataset")
        if self.svc.config.policy("policy.review.separation_of_duties") and ident.username in st["editors"]:
            raise ReviewError("the policy requires a publisher who did not edit this review")
        props = self._load(run_id)
        try:
            pub = Publisher(self.svc.helios.settings).publish(props, self.svc.helios.caller(ident))
        except ModelNotRegistered as exc:
            raise ReviewError(str(exc)) from None
        except Exception as exc:
            if type(exc).__name__ == "PublicationValidationError":
                raise ReviewError(f"Helios refused the model as invalid Ossie: {exc}") from None
            raise
        reg = self.svc.helios.registry()
        rm = reg.registered_model(st["model_id"])
        reg.save_model(rm.model, status="published")
        with self.svc.db.session() as s:
            run = s.get(DiscoveryRun, run_id)
            run.status, run.published_revision = "published", pub.revision_id
            run.summary = {**(run.summary or {}), "published": {"revision": pub.revision_id, "by": ident.username,
                                                                "at": utcnow().isoformat(), "counts": dict(pub.manifest.get("counts", {}) or {})}}
        self.svc.helios.reload()
        self.svc.audit.record(ident.username, "model.publish", target=st["model_id"],
                              details={"run": run_id, "revision": pub.revision_id, "pending_left_out": sum(c.get("pending", 0) for c in st["counts"].values())})
        return {"model_id": st["model_id"], "revision": pub.revision_id}


_SQL = {"SUM", "COUNT", "AVG", "MIN", "MAX", "DISTINCT", "CASE", "WHEN", "THEN", "ELSE", "END", "AND", "OR", "NOT", "NULL",
        "IS", "IN", "AS", "CAST", "NULLIF", "COALESCE", "ROUND", "ABS", "CURRENT_DATE", "DATE", "INTERVAL", "DAY", "BETWEEN",
        "LIKE", "TRUE", "FALSE", "DECIMAL", "DOUBLE", "FLOAT", "INT", "BIGINT", "VARCHAR", "STRING", "LOWER", "UPPER", "IF"}


def _needs_explicit(section: str, risks: list[str], explicit: set[str]) -> bool:
    if section in explicit:
        return True
    if section == "relationships" and "relationships:ambiguous" in explicit and \
            any(r in risks for r in ("data_only_evidence", "ambiguous_target", "orphan_keys")):
        return True
    if "classifications:sensitive" in explicit and "sensitive" in risks:
        return True
    return "unknown_columns" in risks or "low_confidence" in risks


def _cardinality(el: dict, profile: dict) -> str:
    def unique(table: str, col: str) -> bool:
        t = profile.get("tables", {}).get(table, {})
        if any(pk["column"] == col for pk in t.get("primary_keys", [])):
            return True
        s = t.get("stats", {})
        c = s.get("columns", {}).get(col, {})
        n = s.get("row_count")
        return bool(n) and (c.get("ndv_exact") == n or (c.get("non_null") == n and (c.get("ndv") or 0) >= n))
    to_u = unique(el.get("to"), el.get("to_column"))
    from_u = el["from_unique"] if "from_unique" in el else unique(el.get("from"), el.get("from_column"))
    if to_u and from_u:
        return "one_to_one"
    if to_u:
        return "many_to_one"
    return "many_to_many"
