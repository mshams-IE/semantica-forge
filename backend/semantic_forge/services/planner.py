"""Deterministic question planner (no LLM): approved names, synonyms, data values and time windows.

Everything it emits is an approved metric, an approved field and a literal filter value, which
``AskService._validate`` and Helios check again. What it reads:

* metric and field names, labels, descriptions and the model's approved synonyms (Ossie
  ``ai_context.synonyms``), compared with simple singular/plural stemming;
* the distinct values of low-cardinality text fields, read from the warehouse **as the caller**
  through Helios's data policy (``governed_sql``) and cached per user and model for ten minutes,
  so "pumps" becomes ``EQART = 'PUMP'`` and "bearing temperature" ``attribute = 'bearing_temperature'``;
* time windows ("last 7 days", "past 3 months", "this year", "yesterday") on the metric's time field.

Words it could not use are reported in ``unapplied`` so the answer can say so.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
import time
from typing import Any

from semantic_forge.security.identity import Identity

log = logging.getLogger(__name__)

STOP = {"the", "a", "an", "of", "by", "per", "for", "in", "on", "and", "or", "what", "which", "how", "many", "much", "is", "are",
        "was", "were", "show", "me", "list", "give", "total", "number", "with", "to", "from", "each", "all", "do", "does", "have",
        "has", "had", "their", "its", "top", "most", "highest", "lowest", "last", "days", "our", "we", "did", "there", "that",
        "this", "these", "those", "than", "over", "under", "between", "past", "be", "been", "any", "common", "least", "fewest",
        "bottom", "best", "worst", "rank", "ranked", "compare", "across", "during", "within", "since", "week", "weeks", "month",
        "months", "year", "years", "day", "today", "yesterday", "approved", "it", "they", "them", "who", "where", "when", "why",
        # verbs and fillers that carry no filter
        "raise", "raised", "happen", "happened", "occur", "occurred", "see", "get", "got", "make", "need", "want", "report",
        "reported", "please", "can", "could", "would", "should", "will", "you", "tell", "find", "quarter", "quarters", "overall"}
ASC = re.compile(r"\b(lowest|least|fewest|bottom|minimum|smallest)\b")
TOP_N = re.compile(r"\b(?:top|bottom|first|best|worst)\s+(\d{1,4})\b")
NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10, "fourteen": 14, "thirty": 30}
WINDOW = re.compile(r"\b(?:in\s+the\s+|over\s+the\s+|during\s+the\s+)?(?:last|past|previous)\s+(\d+|a|one|two|three|four|five|six|seven|ten|fourteen|thirty)?\s*"
                    r"(day|week|month|quarter|year)s?\b")
_CACHE: dict[tuple[str, str], tuple[float, dict[str, list[tuple[str, str, str]]]]] = {}
_LOCK = threading.Lock()
TTL = 600


def stem(w: str) -> str:
    w = w.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def words(text: str) -> set[str]:
    return {stem(t) for t in re.findall(r"[a-z0-9]+", (text or "").lower().replace("_", " ")) if t not in STOP and len(t) > 1}


def phrase_re(text: str) -> str:
    """A regex for a phrase that also accepts plurals of its last word ("failure mode" → "failure modes")."""
    parts = [re.escape(p) for p in re.findall(r"[a-z0-9]+", text.lower().replace("_", " "))]
    if not parts:
        return r"(?!x)x"
    last = parts[-1]
    tail = rf"(?:{last}|{last}s|{last}es|{last[:-1]}ies)" if last.endswith("y") else rf"(?:{last}|{last}s|{last}es)"
    return r"\b" + r"[\s_-]+".join([*parts[:-1], tail]) + r"\b"


class Planner:
    def __init__(self, svc, ident: Identity, info: dict, model_doc: dict | None):  # noqa: ANN001
        self.svc, self.ident, self.info, self.model = svc, ident, info, info["model"]
        self.doc = model_doc or {}
        self.syn_metric: dict[str, list[str]] = {}
        self.syn_field: dict[tuple[str, str], list[str]] = {}
        for m in self.doc.get("metrics", []):
            self.syn_metric[m["name"]] = list((m.get("ai_context") or {}).get("synonyms") or [])
        for d in self.doc.get("datasets", []):
            for f in d.get("fields", []):
                self.syn_field[(d["name"], f["name"])] = list((f.get("ai_context") or {}).get("synonyms") or [])
        self.datatype = {(d["name"], f["name"]): str(f.get("datatype") or "").lower() for d in self.doc.get("datasets", []) for f in d.get("fields", [])}

    # ------------------------------------------------------------------ metric choice
    def metric_words(self, m: dict) -> set[str]:
        return words(" ".join([m["name"], m.get("description", ""), *self.syn_metric.get(m["name"], [])]))

    def choose_metric(self, question: str, metrics: dict[str, dict], dims_hint: set[str]) -> str | None:
        q = words(question)
        scored = []
        for name, m in metrics.items():
            mw = self.metric_words(m)
            overlap = len(q & mw)
            name_tokens = [stem(t) for t in name.split("_")]
            name_hit = len(q & set(name_tokens))
            extra = len([t for t in name_tokens if t not in q])          # "high_high": the second "high" was not asked for
            extra += max(0, name_tokens.count("high") - question.lower().count("high"))
            if overlap:
                scored.append((overlap + 0.5 * name_hit - 0.4 * extra, -len(name), name))
        if scored:
            return max(scored)[2]
        # "most common X" / "how often X": a count on the dataset that holds X
        if dims_hint and re.search(r"\b(most common|how often|frequen|how many|count|number of)\b", question.lower()):
            counts = [m for m in metrics.values() if str(m.get("expression") or "").upper().startswith(("COUNT", "SUM(CASE"))
                      and m.get("dataset", "").split(".")[-1] in dims_hint]
            counts.sort(key=lambda m: len(str(m.get("expression") or "")))
            return counts[0]["name"] if counts else None
        return None

    # ------------------------------------------------------------------ dimensions
    def field_phrases(self) -> list[tuple[str, str, str]]:
        """(phrase, dataset, field) for every field label, name and approved synonym."""
        out = []
        for d in self.info.get("datasets", []):
            for f in d.get("fields", []):
                for p in {f.get("label") or "", f["name"].replace("_", " "), *self.syn_field.get((d["name"], f["name"]), [])}:
                    if p and len(p) > 1:
                        out.append((p.lower(), d["name"], f["name"]))
        return out

    def dimensions(self, question: str, metric_words: set[str]) -> list[tuple[str, str, str]]:
        q = question.lower()
        hits = []
        for phrase, ds, field in self.field_phrases():
            pr = phrase_re(phrase)
            if re.search(rf"\b(by|per|each|for each|across|which|what|top \d+|bottom \d+|most common|least common)\s+(the\s+)?{pr}", q) \
                    or re.search(rf"{pr}\s+(with|had|has|have)\s+the\s+(most|highest|lowest|least|fewest)", q):
                if words(phrase) <= metric_words:          # "by outage minutes": the words name the metric
                    continue
                hits.append((phrase, ds, field))
        chosen: list[tuple[str, str, str]] = []
        for phrase, ds, field in sorted(hits, key=lambda h: -len(h[0])):   # most specific phrase first
            if any(phrase in c[0] or (c[1], c[2]) == (ds, field) for c in chosen):
                continue
            chosen.append((phrase, ds, field))
        return chosen[:3]

    # ------------------------------------------------------------------ values
    def values(self) -> dict[str, list[tuple[str, str, str]]]:
        """phrase → [(dataset, field, value)], from the warehouse as this user."""
        key = (self.ident.username, self.model)
        with _LOCK:
            hit = _CACHE.get(key)
            if hit and time.monotonic() - hit[0] < TTL:
                return hit[1]
        from semantic_forge.services import governed_sql
        index: dict[str, list[tuple[str, str, str]]] = {}
        for d in self.info.get("datasets", []):
            table = d.get("table") or d.get("source") or ""
            if not governed_sql.TABLE.match(table):
                continue
            for f in d.get("fields", []):
                dtype = self.datatype.get((d["name"], f["name"]), "string")
                if dtype not in ("string", "varchar", "text", "") or not governed_sql.PLAIN.match(f["name"]) \
                        or f.get("role") in ("identifier", "time") or f["name"].lower().endswith(("_id", "id", "nr", "number")):
                    continue
                try:
                    _, rows = governed_sql.run(self.svc, self.ident, self.model, [d["name"]],
                                               f"SELECT DISTINCT {f['name']} FROM {table} LIMIT 201", 201)  # noqa: S608
                except Exception as exc:  # noqa: BLE001 - a field we cannot read is simply not matched
                    log.debug("values of %s.%s unavailable: %s", d["name"], f["name"], exc)
                    continue
                if len(rows) > 200:
                    continue
                for (v,) in rows:
                    if not isinstance(v, str) or len(v) < 3 or v.replace(".", "").isdigit():
                        continue
                    index.setdefault(v.lower().replace("_", " "), []).append((d["name"], f["name"], v))
        with _LOCK:
            _CACHE[key] = (time.monotonic(), index)
        return index

    def value_filters(self, question: str, metric_words: set[str], taken: set[str]) -> tuple[list[tuple[str, str, str, str]], set[str]]:
        """[(matched text, dataset, field, value)] for data values named in the question."""
        q = question.lower()
        found, spans = [], []
        for phrase, places in sorted(self.values().items(), key=lambda kv: -len(kv[0])):
            if words(phrase) <= metric_words or phrase in taken:
                continue
            m = re.search(phrase_re(phrase), q)
            if not m or any(a < m.end() and m.start() < b for a, b in spans):
                continue
            spans.append(m.span())
            ds, field, value = places[0]
            found.append((m.group(0), ds, field, value))
        return found, {w for t in found for w in words(t[0])}

    # ------------------------------------------------------------------ time
    def window(self, question: str, fact: str) -> tuple[dict | None, str | None]:
        q = question.lower()
        today = dt.date.today()
        start, said = None, None
        m = WINDOW.search(q)
        if m:
            n = m.group(1)
            n = NUMBERS.get(n) if n and not n.isdigit() else int(n or 1)
            unit = m.group(2)
            days = {"day": 1, "week": 7, "month": 30, "quarter": 91, "year": 365}[unit] * (n or 1)
            start, said = today - dt.timedelta(days=days), m.group(0).strip()
        elif re.search(r"\byesterday\b", q):
            start, said = today - dt.timedelta(days=1), "yesterday"
        elif re.search(r"\btoday\b", q):
            start, said = today, "today"
        elif (m := re.search(r"\bthis (month|quarter|year)\b", q)):
            unit = m.group(1)
            start = (today.replace(day=1) if unit == "month" else today.replace(month=1, day=1) if unit == "year"
                     else today.replace(month=3 * ((today.month - 1) // 3) + 1, day=1))
            said = m.group(0)
        if not start:
            return None, None
        ds = next((d for d in self.info.get("datasets", []) if d["name"] == fact.split(".")[-1]), None)
        times = [f["name"] for f in (ds or {}).get("fields", [])
                 if f.get("role") == "time" or self.datatype.get((ds["name"], f["name"]), "") in ("datetime", "timestamp", "date")]
        if not times:
            return None, said
        times.sort(key=lambda n: self.datatype.get((ds["name"], n), "") != "datetime")   # prefer the event timestamp
        return {"column": f"{self.model}.{ds['name']}.{times[0]}", "op": ">=", "value": start.isoformat()}, said

    # ------------------------------------------------------------------ entity grouping ("which pumps")
    def display_field(self, dataset: str) -> str | None:
        try:
            import yaml

            from semantic_forge.services.ontology import OntologyService
            act = OntologyService(self.svc).active(model_id=self.model)
            for e in (yaml.safe_load(act["mapping_yaml"]) or {}).get("entities", []) if act and act.get("mapping_yaml") else []:
                if e.get("ossie_element") == dataset and (e.get("identifiers") or {}).get("display"):
                    return e["identifiers"]["display"][0]
        except Exception:  # noqa: BLE001, S110 - fall back to label heuristics below
            pass
        ds = next((d for d in self.info.get("datasets", []) if d["name"] == dataset), {})
        for f in ds.get("fields", []):
            if re.search(r"name|description|text", f"{f['name']} {f.get('label', '')}", re.I):
                return f["name"]
        return None

    # ------------------------------------------------------------------ the plan
    def plan(self, question: str, scope_metrics: set[str] | None) -> dict[str, Any]:
        q = question.lower()
        metrics = {m["name"]: m for m in self.info.get("metrics", []) if scope_metrics is None or m["name"] in scope_metrics}
        dims_pre = self.dimensions(question, set())
        name = self.choose_metric(question, metrics, {d[1] for d in dims_pre})
        if not name:
            return {"answerable": False, "missing": "No approved metric matches this question. Use a metric name or synonym, or connect an LLM."}
        mw = self.metric_words(metrics[name])
        fact = metrics[name].get("dataset", "")
        dims = self.dimensions(question, mw)
        used = {w for d in dims for w in words(d[0])}
        filters, assumptions = [], []
        values, value_words = self.value_filters(question, mw, {d[0] for d in dims})
        group_entity = None
        for text, ds, field, value in values:
            col = f"{self.model}.{ds}.{field}"
            if any(f["column"] == col for f in filters):
                continue
            filters.append({"column": col, "op": "=", "value": value})
            assumptions.append(f"“{text}” read as {field} = {value}")
            if re.search(rf"\bwhich\s+{re.escape(text)}\b", q) and not dims:      # "which pumps" → one row per pump
                group_entity = ds
        if group_entity and (disp := self.display_field(group_entity)):
            dims.append((disp, group_entity, disp))
        window, said = self.window(question, fact)
        if window:
            filters.append(window)
            assumptions.append(f"“{said}” read as {window['column'].split('.')[-1]} on or after {window['value']}")
        ascending = bool(ASC.search(q))
        top = TOP_N.search(q)
        # words that carried no meaning in the plan
        meaningful = words(question) - mw - used - value_words - words(said or "") - {stem(w) for w in ("most", "many", "much")}
        unapplied = sorted(meaningful - {"which", "what", "how"})
        unapplied_time = said if (said and not window) else None
        plan = {"answerable": True, "metrics": [name], "dimensions": [f"{self.model}.{d[1]}.{d[2]}" for d in dims][:3],
                "filters": filters, "order_by": [f"{'' if ascending else '-'}{name}"], "limit": int(top.group(1)) if top else 50,
                "top_n": bool(top), "assumptions": assumptions or ["Deterministic planner: approved names, synonyms and data values only."],
                # "which pumps had readings above the limit" lists only those that did; a ranking ("which sites have the most …") keeps all
                "only_nonzero": bool(re.match(r"\s*which\b", q) and re.search(r"\b(had|have|has|with|were|was)\b", q)
                                     and not re.search(r"\b(most|least|highest|lowest|fewest|top|bottom|rank)\b", q)),
                "unapplied": unapplied, "unapplied_time": unapplied_time}
        return plan


def model_doc(svc, model_id: str) -> dict | None:  # noqa: ANN001
    from semantic_forge.services import registry
    try:
        return json.loads(registry.document(svc, model_id, None, "json"))
    except Exception:  # noqa: BLE001
        return None
