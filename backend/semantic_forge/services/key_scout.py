"""Key scout: relationship discovery for warehouses whose key columns don't follow naming
conventions (SAP's EQUNR, TPLNR, AUFNR; PI AF's attribute columns).

Helios 0.3.0's profiler shortlists primary and foreign keys by name suffix (``_sk``,
``_id``, ``_key``). On SAP-style schemas that misses most real keys. The scout extends a
Helios profile using Helios's own machinery:

* primary-key candidates: any non-null column whose approximate distinct count is close to
  the row count, verified with an exact ``COUNT(DISTINCT)`` (the same check Helios runs);
* foreign-key candidates: columns of the same type family whose values could fit,
  ranked by name evidence (the same name; one name containing the other, as in
  ``sap_equnr`` and ``EQUNR``);
* overlap measured with Helios's ``TableProfiler.measure_overlap`` (distinct values that
  exist in the target), within a bounded number of checks.

Findings with name and data evidence join the profile's ``relationships``. Findings with
data evidence only join ``suggested_relationships``, which Helios's proposer asks the LLM to
judge. Every finding is tagged ``"scout": true`` so review shows where it came from.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlglot import exp

log = logging.getLogger(__name__)

ID_FAMILIES = ("integer", "string")


def _family(t: str) -> str:
    from helios_model.profile import _family as helios_family
    return helios_family(t)


_ID_TOKENS = ("id", "nr", "no", "num", "key", "code", "tag", "sk")


def _identifier_like(col: str) -> bool:
    c = col.lower()
    return c.endswith(_ID_TOKENS) or any(t in c.split("_") for t in _ID_TOKENS)


def name_score(fk_col: str, pk_col: str) -> float:
    a, b = fk_col.lower(), pk_col.lower()
    if a == b:
        return 0.9
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 4 and short in long_:
        return 0.8
    return 0.0


def scout(profiler, harvest: dict, profile: dict, *, max_checks: int = 150, threshold: float = 0.95,
          caller=None) -> dict[str, Any]:  # noqa: ANN001
    """Extend ``profile`` in place; returns a summary of what was added."""
    tables = profile.get("tables", {})
    added_pks: list[tuple[str, str]] = []
    # ---------------------------------------------------------------- primary keys by data, not by name
    # Only for tables Helios found no key for; one key per table, the most identifier-like
    # unique column (an identifier-like name first, then column order).
    for tkey, p in tables.items():
        stats = p.get("stats", {})
        n = stats.get("row_count") or 0
        if not n or p.get("primary_keys"):
            continue
        cols = list(stats.get("columns", {}).items())
        ranked = sorted(range(len(cols)), key=lambda i: (0 if _identifier_like(cols[i][0]) else 1, i))
        for i in ranked:
            col, s = cols[i]
            if _family(s.get("type", "")) not in ID_FAMILIES or s.get("non_null") != n or (s.get("ndv") or 0) < n * 0.85:
                continue
            d = profiler.dialect
            exact = int(profiler._query(exp.select(d.count_distinct(d.column(col))).from_(d.table(tkey)), caller)[0][0])
            s["ndv_exact"] = exact
            if exact == n:
                p.setdefault("primary_keys", []).append({"column": col, "confidence": 0.85, "scout": True})
                added_pks.append((tkey, col))
                break
    # ---------------------------------------------------------------- candidate pairs
    known = {(r["from"], r["from_column"]) for r in profile.get("relationships", []) + profile.get("suggested_relationships", [])}
    targets = [(tkey, pk["column"], _family(p["stats"]["columns"][pk["column"]]["type"]), p["stats"]["row_count"])
               for tkey, p in tables.items() for pk in p.get("primary_keys", [])]
    cands: list[dict] = []
    for tkey, p in tables.items():
        own_pks = {pk["column"] for pk in p.get("primary_keys", [])}
        for col, s in p.get("stats", {}).get("columns", {}).items():
            fam = _family(s.get("type", ""))
            if fam not in ID_FAMILIES or (tkey, col) in known or (s.get("ndv") or 0) < 2:
                continue
            for ptkey, pcol, pfam, prows in targets:
                if ptkey == tkey or pfam != fam or (s.get("ndv") or 0) > prows * 1.05:
                    continue
                score = name_score(col, pcol)
                if col in own_pks and score == 0:
                    continue   # a table's own key refers elsewhere only with name evidence (1:1 links)
                if score == 0 and (s.get("ndv") or 0) < 10:
                    continue   # short code lists overlap by chance; only names can justify them
                cands.append({"from": tkey, "from_column": col, "to": ptkey, "to_column": pcol,
                              "name_score": score, "to_rows": prows})
    cands.sort(key=lambda c: (-c["name_score"], c["to_rows"]))
    checked = cands[:max_checks]
    best: dict[tuple, dict] = {}
    for c in checked:
        try:
            m = profiler.measure_overlap(c, caller=caller)
        except Exception as exc:  # noqa: BLE001 - one bad pair must not sink the profile
            log.warning("overlap check %s.%s -> %s.%s failed: %s", c["from"], c["from_column"], c["to"], c["to_column"], exc)
            continue
        k = (m["from"], m["from_column"])
        rank = (m["match_ratio"], m["name_score"], -m["to_rows"])
        if k not in best or rank > (best[k]["match_ratio"], best[k]["name_score"], -best[k]["to_rows"]):
            best[k] = m
    rels, sugg = [], []
    for m in best.values():
        if m["match_ratio"] < threshold:
            continue
        m["scout"] = True
        # cardinality evidence: is the referring column itself unique (a one-to-one link)?
        fs = tables.get(m["from"], {}).get("stats", {})
        n = fs.get("row_count") or 0
        if n and fs.get("columns", {}).get(m["from_column"], {}).get("non_null") == n:
            d = profiler.dialect
            exact = int(profiler._query(exp.select(d.count_distinct(d.column(m["from_column"]))).from_(d.table(m["from"])), caller)[0][0])
            m["from_unique"] = exact == n
        else:
            m["from_unique"] = False
        (rels if m["name_score"] > 0 else sugg).append(m)
    profile.setdefault("relationships", []).extend(rels)
    profile.setdefault("suggested_relationships", []).extend(sugg)
    summary = {"primary_keys_added": [f"{t}.{c}" for t, c in added_pks], "pairs_checked": len(checked),
               "pairs_skipped": max(0, len(cands) - len(checked)), "relationships_added": len(rels), "suggested_added": len(sugg)}
    profile["semantic_forge_scout"] = summary
    return summary
