"""Ask Enterprise Data: answers grounded in approved semantics, never free text-to-SQL.

question → scope (data product or published models) → search approved semantics (Helios)
→ resolve a plan of metrics, dimensions and filters (LLM planner, or the deterministic planner
without an LLM) → validate the plan against the model → Helios compiles the SQL (one fact
per query; several facts become a visible multi-query plan) → authorize and run as the
caller (Helios data policy; the warehouse enforces access) → explain with the LLM using
only the returned rows → evidence, chart and a stored trace.

If the approved semantics cannot answer the question, the answer is a refusal that says
what is missing; the system does not guess SQL.
"""
from __future__ import annotations

import concurrent.futures
import json
import logging
import re
import time
import uuid
from decimal import Decimal
from typing import Any

from semantic_forge.db import QueryTrace
from semantic_forge.security.identity import Identity

log = logging.getLogger(__name__)
_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="sf-query")
OPS = {"=", "!=", "<>", ">", ">=", "<", "<=", "in", "not in", "like", "is null", "is not null", "between"}
STOP = {"the", "a", "an", "of", "by", "per", "for", "in", "on", "and", "or", "what", "which", "how", "many", "much", "is", "are",
        "was", "were", "show", "me", "list", "give", "total", "number", "with", "to", "from", "each", "all", "do", "does", "have", "has",
        "their", "its", "top", "most", "highest", "lowest", "last", "days", "our", "we"}

PLANNER_SYSTEM = """You are the query planner of a governed semantic layer. You never write SQL.
Given a business question and the APPROVED semantic model (metrics, dimensions, filterable fields), choose
which approved metrics, dimensions and filters answer it. Rules:
- Use only metric names and field identifiers that appear in the model. Never invent one.
- Dimensions and filter columns are the fully qualified identifiers given (model.dataset.field).
- Filter ops: =, !=, >, >=, <, <=, in, not in, like, is null, is not null, between. Values must be literals.
- If the model cannot answer the question, set "answerable": false and say precisely which business concept,
  metric or relationship is missing.
- State assumptions you make (time windows, interpretations).
Return JSON: {"answerable": true|false, "missing": "...", "metrics": [...], "dimensions": [...],
"filters": [{"column": "...", "op": "...", "value": ...}], "order_by": ["-metric_name"], "limit": 20, "assumptions": ["..."]}"""

EXPLAIN_SYSTEM = """You explain the result of a governed query to a business user in 2-4 sentences.
Use only the numbers in the rows given; do not compute new figures beyond simple comparisons, and do not add facts.
Mention the metric definitions where helpful. If rows are empty, say no data matched. Plain text, no markdown tables."""


class AskError(RuntimeError):
    pass


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


_NUMERIC = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")


def _json(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return str(v)


def _number(v: Any) -> Any:
    """Metric values arrive as text when the engine returns decimals (Helios serialises them with str()).
    Turn them back into numbers so they sort, chart and format as numbers."""
    if isinstance(v, str) and _NUMERIC.match(v.strip()):
        f = float(v)
        return int(f) if f.is_integer() and "." not in v and "e" not in v.lower() else f
    return v


def fmt(v: Any) -> str:
    """A number for people: thousands separators, at most two decimals."""
    if isinstance(v, bool) or not isinstance(v, int | float):
        return str(v)
    if isinstance(v, int) or float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.2f}" if abs(v) >= 1 else f"{v:.3g}"


ASC_WORDS = re.compile(r"\b(lowest|least|fewest|bottom|minimum|smallest|worst performing|lowest performing)\b")
TOP_N = re.compile(r"\b(?:top|bottom|first|best|worst)\s+(\d{1,4})\b")


class AskService:
    def __init__(self, svc):  # noqa: ANN001
        self.svc = svc
        from helios_serve import load_registry
        self.tools = load_registry()

    # ------------------------------------------------------------------ helpers
    def _call(self, name: str, caller, **args: Any) -> dict:  # noqa: ANN001
        return self.tools.call(name, caller, self.svc.helios.stores, **args)

    def llm(self):  # noqa: ANN201
        from semantic_forge.services.discovery import DiscoveryService
        d = DiscoveryService(self.svc)
        return d.llm() if d.llm_ready() else None

    def _model_info(self, caller, model_id: str) -> dict:  # noqa: ANN001
        desc = self._call("describe_model", caller, model=model_id)
        if "error" in desc:
            raise AskError(desc.get("message", desc["error"]))
        return desc

    # ------------------------------------------------------------------ the pipeline
    def ask(self, ident: Identity, question: str, *, model: str | None = None, product: str | None = None,
            channel: str = "ask", limit: int | None = None) -> dict[str, Any]:
        t0 = time.monotonic()
        steps: list[dict] = []
        caller = self.svc.helios.caller(ident)

        def step(name: str, detail: str, status: str = "ok", started: float | None = None, **data: Any) -> None:
            steps.append({"step": name, "detail": detail, "status": status,
                          "ms": round((time.monotonic() - (started or t0)) * 1000, 1), **data})

        question = question.strip()[:2000]
        result: dict[str, Any] = {"question": question, "steps": steps}
        try:
            # 1. scope
            s = time.monotonic()
            scope_metrics: set[str] | None = None
            pinned: str | None = None
            if product:
                from semantic_forge.services.products import ProductService
                p = ProductService(self.svc).get(product)
                if p["status"] not in ("published", "active"):
                    raise AskError(f"data product {product!r} is {p['status']}; only published products can be asked")
                model = p["model_id"]
                scope_metrics = set(p["spec"].get("metrics", []))
                pinned = p["spec"].get("pinned_revision")
                result["product"] = {"id": p["id"], "name": p["name"], "version": p["version"]}
            candidates = [model] if model else [m["name"] for m in self._call("list_models", caller).get("models", [])]
            if not candidates:
                return self._refuse(ident, result, steps, "No semantic model is published yet.", channel, t0)
            step("scope", f"Data product {product}" if product else (f"Model {model}" if model else f"{len(candidates)} published model(s)"), started=s)

            # 2. search approved semantics
            s = time.monotonic()
            best, best_score, matches_by_model = None, -1.0, {}
            for mid in candidates:
                found = self._call("search_semantics", caller, question=question, limit=12, model=mid).get("matches", [])
                if scope_metrics is not None:
                    found = [m for m in found if m["kind"] != "metric" or m["name"] in scope_metrics]
                matches_by_model[mid] = found
                qt = set(_tokens(question))

                def overlap(m: dict, qt: set = qt) -> int:
                    return len(qt & set(_tokens(f"{m.get('name', '')} {m.get('description', '')} {m.get('column', '')}".replace("_", " "))))
                metric_hits = [overlap(m) for m in found if m["kind"] == "metric"]
                score = 2.0 * max(metric_hits, default=0) + 0.5 * sum(overlap(m) for m in found if m["kind"] != "metric")
                if score > best_score:
                    best, best_score = mid, score
            model = best
            matches = matches_by_model.get(model, [])
            step("search", f"{len(matches)} approved element(s) matched in {model}", started=s,
                 matches=[{"kind": m["kind"], "name": m.get("name"), "column": m.get("column")} for m in matches[:8]])

            # 3. resolve a plan
            s = time.monotonic()
            info = self._model_info(caller, model)
            llm = self.llm()
            if llm:
                plan = self._plan_llm(llm, question, info, scope_metrics)
            else:
                from semantic_forge.services.planner import Planner, model_doc
                plan = Planner(self.svc, ident, info, model_doc(self.svc, model)).plan(question, scope_metrics)
            if limit and not plan.get("top_n"):
                plan["limit"] = limit
            planner = "llm" if llm else "deterministic"
            result.update(model=model, planner=planner, plan=plan)
            if not plan.get("answerable") or not plan.get("metrics"):
                missing = plan.get("missing") or "No approved metric matches this question."
                step("resolve", missing, status="refused", started=s)
                qwords = set(_tokens(question))
                near = [m["name"] for m in matches if m["kind"] == "metric"
                        and qwords & set(_tokens(f"{m['name'].replace('_', ' ')} {m.get('description', '')}"))][:5]
                return self._refuse(ident, result, steps, missing, channel, t0, suggestions=near)
            errors = self._validate(plan, info, scope_metrics)
            if errors:
                step("resolve", "; ".join(errors), status="refused", started=s)
                return self._refuse(ident, result, steps, "The plan used semantics the model does not define: " + "; ".join(errors), channel, t0)
            step("resolve", f"{planner} planner: metrics {', '.join(plan['metrics'])}"
                            + (f" by {', '.join(d.split('.')[-1] for d in plan.get('dimensions', []))}" if plan.get("dimensions") else ""), started=s)

            # 4. one governed query per fact
            metric_fact = {m["name"]: m.get("dataset") for m in info.get("metrics", [])}
            groups: dict[str, list[str]] = {}
            for m in plan["metrics"]:
                groups.setdefault(metric_fact.get(m) or "?", []).append(m)
            if len(groups) > 1:
                step("plan", f"Metrics span {len(groups)} fact datasets: running {len(groups)} governed queries and combining them on shared dimensions",
                     status="ok", parts=[{"fact": f, "metrics": ms} for f, ms in groups.items()])
            row_cap = int(self.svc.config.policy("policy.query.row_limit"))
            timeout = int(self.svc.config.policy("policy.query.timeout_seconds"))
            parts = []
            for fact, metrics in groups.items():
                args = {"metrics": metrics, "dimensions": plan.get("dimensions") or None, "filters": plan.get("filters") or None,
                        "limit": min(int(plan.get("limit") or row_cap), row_cap), "model": model}
                s = time.monotonic()
                compiled = self._call("compile_query", caller, **args)
                dropped = []
                while "error" in compiled and args.get("filters"):
                    # a filter the model cannot join to this metric is dropped and reported, never silently ignored
                    bad = next((f for f in args["filters"] if f["column"].split(".")[-1] in compiled.get("message", "")
                                or f["column"].split(".")[-2] in compiled.get("message", "")), args["filters"][-1])
                    args["filters"] = [f for f in args["filters"] if f is not bad] or None
                    dropped.append(bad)
                    compiled = self._call("compile_query", caller, **args)
                if dropped:
                    plan.setdefault("dropped_filters", []).extend(dropped)
                    plan["filters"] = [f for f in plan.get("filters", []) if f not in dropped]
                if "error" in compiled:
                    step("compile", compiled.get("message", compiled["error"]), status="refused", started=s)
                    return self._refuse(ident, result, steps, compiled.get("message", "Helios refused the request."), channel, t0)
                step("compile", f"Helios compiled {fact} with {len(compiled.get('joins', []))} join(s)", started=s,
                     dataset=compiled.get("dataset"), joins=compiled.get("joins", []))
                s = time.monotonic()
                order = self._order_for(plan, metrics, compiled)
                try:
                    if order:
                        out = _POOL.submit(self._run_ordered, ident, model, info, compiled, order, args["limit"]).result(timeout=timeout)
                    else:
                        out = _POOL.submit(self._call, "run_query", caller, **args).result(timeout=timeout)
                except concurrent.futures.TimeoutError:
                    step("execute", f"no result within {timeout}s", status="error", started=s)
                    raise AskError(f"the query did not finish within the {timeout}s limit") from None
                if "error" in out:
                    denied = out["error"] in ("data_access_denied", "access_denied", "permission_denied") or "denied" in out["error"]
                    step("authorize" if denied else "execute", out.get("message", out["error"]), status="denied" if denied else "error", started=s)
                    result.update(status="denied" if denied else "error", message=out.get("message", out["error"]))
                    return self._finish(ident, result, steps, channel, t0)
                rows = [{c: (_number(_json(v)) if c in metrics else _json(v)) for c, v in zip(out["columns"], r, strict=False)}
                        for r in out["rows"]]
                step("execute", f"{len(rows)} row(s), run as {ident.username}", started=s)
                parts.append({"fact": fact, "metrics": metrics, "sql": out.get("sql") or compiled["sql"], "columns": out["columns"],
                              "rows": rows, "dataset": compiled.get("dataset"), "joins": compiled.get("joins", [])})

            # 5. combine, chart, evidence
            dims = [d.split(".")[-1] for d in plan.get("dimensions") or []]
            columns, rows = self._combine(parts, dims)
            if plan.get("order_by"):
                key = plan["order_by"][0].lstrip("+-")
                rev = plan["order_by"][0].startswith("-")
                if key in columns:
                    present = [r for r in rows if isinstance(r.get(key), int | float)]
                    present.sort(key=lambda r: r[key], reverse=rev)
                    rows = present + [r for r in rows if not isinstance(r.get(key), int | float)]   # no value: last
            if plan.get("limit") and plan.get("top_n"):
                rows = rows[: int(plan["limit"])]
            if plan.get("only_nonzero") and plan["metrics"][0] in columns:     # "which pumps had …": only those that did
                rows = [r for r in rows if r.get(plan["metrics"][0]) not in (0, None)]
            result.update(columns=columns, rows=rows[:row_cap], combined=len(parts) > 1, labels=self._labels(columns, info),
                          sql=[p["sql"] for p in parts], chart=self._chart(columns, rows, dims, info))
            result["evidence"] = self._evidence(info, plan, parts, model, pinned, ident)
            result["evidence"]["documents"] = self._documents(ident, info, dims, rows, model)
            # 6. explain
            s = time.monotonic()
            result["answer"] = self._explain(llm, question, plan, columns, rows, info)
            step("explain", "LLM summary of the returned rows" if llm else "Template summary (no LLM configured)", started=s)
            not_applied = self._not_applied(plan)          # includes filters dropped while compiling
            result["interpretation"] = self._interpretation(plan, result.get("labels", {}))
            if not_applied:
                result.update(partial=True, not_applied=not_applied)
                step("interpret", "Partly answered: not applied — " + "; ".join(not_applied), status="partial")
            result["status"] = "answered"
            return self._finish(ident, result, steps, channel, t0)
        except AskError as exc:
            step("error", str(exc), status="error")
            result.update(status="error", message=str(exc))
            return self._finish(ident, result, steps, channel, t0)

    # ------------------------------------------------------------------ honesty about the plan
    @staticmethod
    def _not_applied(plan: dict) -> list[str]:
        """Parts of the question the governed plan did not apply, in the user's words."""
        out = [f"\u201c{w}\u201d" for w in plan.get("unapplied") or []]
        if plan.get("unapplied_time"):
            out.append(f"the time window \u201c{plan['unapplied_time']}\u201d (the metric has no time field)")
        for f in plan.get("dropped_filters") or []:
            out.append(f"the filter {f['column'].split('.')[-1]} {f['op']} {f.get('value')} (not joinable to this metric)")
        return out

    @staticmethod
    def _interpretation(plan: dict, labels: dict) -> str:
        """What was actually answered, as one line: "Corrective work order count by Failure mode, where EQART = PUMP"."""
        m = plan["metrics"][0]
        text = labels.get(m, m.replace("_", " ")).capitalize() if m in labels else m.replace("_", " ").capitalize()
        dims = [labels.get(d.split(".")[-1], d.split(".")[-1]) for d in plan.get("dimensions") or []]
        if dims:
            text += " by " + ", ".join(dims)
        conds = [f"{f['column'].split('.')[-1]} {f['op']} {f.get('value')}" for f in plan.get("filters") or []]
        text += (", where " + " and ".join(conds)) if conds else ", all records, all time"
        return text

    # ------------------------------------------------------------------ ordered execution
    @staticmethod
    def _order_for(plan: dict, metrics: list[str], compiled: dict) -> tuple[str, bool] | None:
        """(column, descending) when the answer is a ranking over groups: then the database must sort
        before it limits, or "highest" would be picked from an arbitrary subset of rows."""
        if not plan.get("dimensions") or not plan.get("order_by"):
            return None
        key = plan["order_by"][0].lstrip("+-")
        if key not in metrics or key not in (compiled.get("columns") or [key]) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            return None
        return key, plan["order_by"][0].startswith("-")

    def _run_ordered(self, ident: Identity, model: str, info: dict, compiled: dict, order: tuple[str, bool], limit: int) -> dict:
        """Run Helios's compiled SQL with ORDER BY … LIMIT added, under the same per-user data policy
        Helios applies to run_query (services/governed_sql.py). Only the ordering is added: the
        SELECT, joins, filters and grouping are exactly what Helios compiled."""
        from semantic_forge.services import governed_sql
        from semantic_forge.services.governed_sql import GovernedSQLDenied
        col, desc = order
        by_table = {d.get("table") or d.get("source"): d["name"] for d in info.get("datasets", [])}
        datasets = sorted({by_table.get(t, t.split(".")[-1]) for t in [compiled.get("dataset"), *compiled.get("joins", [])] if t})
        base = re.sub(r"\s+LIMIT\s+\d+\s*;?\s*$", "", compiled["sql"].strip(), flags=re.I)
        sql = f"SELECT * FROM ({base}) sf_ranked ORDER BY {col} {'DESC' if desc else 'ASC'} NULLS LAST LIMIT {int(limit)}"  # noqa: S608
        try:
            cols, rows = governed_sql.run(self.svc, ident, model, datasets, sql, int(limit))
        except GovernedSQLDenied as exc:
            return {"error": "data_access_denied", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001 - reported as an execution error, like run_query's
            return {"error": "execution_failed", "message": f"{type(exc).__name__}: {str(exc)[:300]}"}
        return {"columns": cols, "rows": rows, "sql": sql}

    @staticmethod
    def _labels(columns: list[str], info: dict) -> dict[str, str]:
        """Business labels for result columns (EQART → Equipment type), from the approved model."""
        names: dict[str, str] = {}
        for d in info.get("datasets", []):
            for f in d.get("fields", []):
                if f.get("label"):
                    names.setdefault(f["name"], f["label"])
        out = {}
        for c in columns:
            out[c] = names.get(c) or c.replace("_", " ").capitalize()
        return out

    # ------------------------------------------------------------------ planners
    def _model_card(self, info: dict, scope_metrics: set[str] | None) -> dict:
        model = info["model"]
        metrics = [{"name": m["name"], "description": m.get("description", ""), "dataset": m.get("dataset")}
                   for m in info.get("metrics", []) if scope_metrics is None or m["name"] in scope_metrics]
        fields = []
        for d in info.get("datasets", []):
            for f in d.get("fields", []):
                if f.get("role") in ("dimension", "identifier", "time", "foreign_key", "attribute"):
                    fields.append({"id": f"{model}.{d['name']}.{f['name']}", "label": f.get("label"), "description": (f.get("description") or "")[:160]})
        return {"metrics": metrics, "fields": fields}

    def _plan_llm(self, llm, question: str, info: dict, scope_metrics: set[str] | None) -> dict:  # noqa: ANN001
        card = self._model_card(info, scope_metrics)
        out = llm.complete_json(PLANNER_SYSTEM, json.dumps({"question": question, "model": card}))
        if not isinstance(out, dict):
            return {"answerable": False, "missing": "the planner returned no plan"}
        return {"answerable": bool(out.get("answerable", True)), "missing": out.get("missing") or "",
                "metrics": [str(m) for m in out.get("metrics") or []][:10], "dimensions": [str(d) for d in out.get("dimensions") or []][:5],
                "filters": [f for f in out.get("filters") or [] if isinstance(f, dict)][:10], "order_by": [str(o) for o in out.get("order_by") or []][:3],
                "limit": out.get("limit") or 50, "assumptions": [str(a) for a in out.get("assumptions") or []][:5]}

    def _validate(self, plan: dict, info: dict, scope_metrics: set[str] | None) -> list[str]:
        model = info["model"]
        metrics = {m["name"] for m in info.get("metrics", [])}
        fields = {f"{model}.{d['name']}.{f['name']}" for d in info.get("datasets", []) for f in d.get("fields", [])}
        errors = [f"unknown metric {m!r}" for m in plan["metrics"] if m not in metrics]
        if scope_metrics is not None:
            errors += [f"metric {m!r} is not part of this data product" for m in plan["metrics"] if m in metrics and m not in scope_metrics]
        errors += [f"unknown dimension {d!r}" for d in plan.get("dimensions", []) if d not in fields]
        for f in plan.get("filters", []):
            if f.get("column") not in fields:
                errors.append(f"unknown filter column {f.get('column')!r}")
            if str(f.get("op", "")).lower() not in OPS:
                errors.append(f"unsupported filter operator {f.get('op')!r}")
        return errors

    # ------------------------------------------------------------------ results
    @staticmethod
    def _combine(parts: list[dict], dims: list[str]) -> tuple[list[str], list[dict]]:
        if len(parts) == 1:
            return parts[0]["columns"], parts[0]["rows"]
        columns = dims + [m for p in parts for m in p["metrics"]]
        merged: dict[tuple, dict] = {}
        for p in parts:
            for r in p["rows"]:
                k = tuple(r.get(d) for d in dims)
                merged.setdefault(k, {d: r.get(d) for d in dims}).update({m: r.get(m) for m in p["metrics"]})
        return columns, list(merged.values())

    @staticmethod
    def _chart(columns: list[str], rows: list[dict], dims: list[str], info: dict) -> dict | None:
        if not rows or not dims:
            return None
        metrics = [c for c in columns if c not in dims]
        time_fields = {f["name"] for d in info.get("datasets", []) for f in d.get("fields", []) if f.get("role") == "time"}
        kind = "line" if dims[0] in time_fields else "bar"
        return {"type": kind, "x": dims[0], "series": metrics[:3], "stack_by": dims[1] if len(dims) > 1 else None}

    def _documents(self, ident: Identity, info: dict, dims: list[str], rows: list[dict], model: str) -> list[dict]:
        """Documents that mention identifier values in the answer (identifier = a field with the
        identifier role, or a display/alias column of the active ontology mapping)."""
        from semantic_forge.services.documents import DocumentService
        ds = DocumentService(self.svc)
        if not ds.enabled() or not dims or not rows:
            return []
        id_fields = {f["name"] for d in info.get("datasets", []) for f in d.get("fields", []) if f.get("role") == "identifier"}
        try:
            from semantic_forge.services.ontology import OntologyService
            import yaml as _yaml
            act = OntologyService(self.svc).active(model_id=model)
            for e in (_yaml.safe_load(act["mapping_yaml"]) or {}).get("entities", []) if act and act.get("mapping_yaml") else []:
                ids = e.get("identifiers") or {}
                id_fields |= set(ids.get("primary", [])) | set(ids.get("display", [])) | set(ids.get("aliases", []))
        except Exception:  # noqa: BLE001, S110 - documents are an optional enrichment
            log.debug("ontology identifiers unavailable for document links")
        values = [str(r[d]) for d in dims if d in id_fields for r in rows[:10] if r.get(d) is not None]
        try:
            return ds.related(ident, list(dict.fromkeys(values)), limit=5)
        except Exception:  # noqa: BLE001
            return []

    def _evidence(self, info: dict, plan: dict, parts: list[dict], model: str, pinned: str | None, ident: Identity) -> dict:
        datasets = {d["name"]: d for d in info.get("datasets", [])}
        defs = [{"name": m["name"], "description": m.get("description", ""), "expression": m.get("expression"), "dataset": m.get("dataset")}
                for m in info.get("metrics", []) if m["name"] in plan["metrics"]]
        tables = sorted({datasets[x.split(".")[-1]].get("table") or x for p in parts for x in [p["dataset"], *p["joins"]] if x and x.split(".")[-1] in datasets})
        from semantic_forge.services import registry
        try:
            active = registry.revisions(self.svc, model)["active"]
        except Exception:  # noqa: BLE001
            active = None
        stores = self.svc.helios.stores
        reg = stores.registry
        src = (reg.registered_model(model).model.data_sources or [None])[0] if reg.registered_model(model) else None
        conn = self.svc.helios.settings.connection(reg.data_source(src.data_source_id).connection_ref) if src and reg.data_source(src.data_source_id) else None
        mode = conn.identity.value if conn else "unknown"
        identity = {"user": ident.username, "mode": mode,
                    "note": {"impersonate": "Impala ran the query as this user (doAs); Helios verifies EFFECTIVE_USER().",
                             "token": "The warehouse ran the query with this user's own token.",
                             "service": "Demo data: DuckDB has no users; the synthetic pack is readable by any signed-in user."}.get(mode, "")}
        return {"definitions": defs, "tables": tables, "join_path": [p["joins"] for p in parts], "facts": [p["dataset"] for p in parts],
                "model": model, "revision": pinned or active, "pinned": bool(pinned), "identity": identity,
                "assumptions": plan.get("assumptions", []), "filters": plan.get("filters", [])}

    def _explain(self, llm, question: str, plan: dict, columns: list[str], rows: list[dict], info: dict) -> str:  # noqa: ANN001
        if llm:
            defs = {m["name"]: m.get("description", "") for m in info.get("metrics", []) if m["name"] in plan["metrics"]}
            try:
                text = llm.complete(EXPLAIN_SYSTEM, json.dumps({"question": question, "definitions": defs, "columns": columns,
                                                                "rows": rows[:25], "row_count": len(rows)}, default=str))
                if text and text.strip():
                    return text.strip()[:1500]
            except Exception as exc:  # noqa: BLE001 - the numbers stand without the summary
                log.warning("explanation failed: %s", exc)
        if not rows:
            return "No data matched the question."
        metric = plan["metrics"][0]
        labels = self._labels(columns, info)
        dims = [c for c in columns if c not in plan["metrics"]]
        name = labels.get(metric, metric).lower() if metric in labels else metric.replace("_", " ")
        if not dims:
            return f"{name[:1].upper() + name[1:]}: {fmt(rows[0].get(metric))}."
        ascending = bool(plan.get("order_by")) and not plan["order_by"][0].startswith("-")
        ranked = [r for r in rows if isinstance(r.get(metric), int | float)]
        ranked.sort(key=lambda r: r[metric], reverse=not ascending)
        lead = ", ".join(f"{' · '.join(str(r.get(d)) for d in dims)} ({fmt(r.get(metric))})" for r in ranked[:3])
        word = "Lowest" if ascending else "Highest"
        what = labels.get(dims[0], dims[0]).lower()
        return f"{word} {name} across {len(rows)} {what} value(s): {lead}."

    # ------------------------------------------------------------------ records
    def _refuse(self, ident, result, steps, reason, channel, t0, suggestions=None):  # noqa: ANN001, ANN202
        result.update(status="refused", message=reason, suggestions=suggestions or [])
        return self._finish(ident, result, steps, channel, t0)

    def _finish(self, ident: Identity, result: dict, steps: list, channel: str, t0: float) -> dict:
        result["duration_ms"] = round((time.monotonic() - t0) * 1000, 1)
        tid = uuid.uuid4().hex[:16]
        result["trace_id"] = tid
        with self.svc.db.session() as s:
            s.add(QueryTrace(id=tid, actor=ident.username, channel=channel, question=result["question"], model_id=result.get("model"),
                             revision=(result.get("evidence") or {}).get("revision"), product_id=(result.get("product") or {}).get("id"),
                             status=result.get("status", "error"), planner=result.get("planner", "none"), plan=result.get("plan") or {},
                             sql=result.get("sql") or [], steps=steps, row_count=len(result.get("rows") or []),
                             duration_ms=result["duration_ms"], answer=result.get("answer") or result.get("message")))
        self.svc.audit.record(ident.username, f"ask.{result.get('status', 'error')}", target=result.get("model"),
                              outcome={"answered": "ok", "refused": "ok", "denied": "denied"}.get(result.get("status", ""), "error"),
                              details={"trace": tid, "planner": result.get("planner"), "rows": len(result.get("rows") or [])})
        return result
