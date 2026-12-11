"""Graph views for the relationship explorer: metadata and relationships only, never
operational rows. Built from a discovery run (harvest, profile, proposals, decisions) or
from a published Ossie model."""
from __future__ import annotations

from typing import Any


def from_run(svc, run_id: str) -> dict[str, Any]:  # noqa: ANN001
    from helios_cortex.runs import RunStore
    from helios_model import Proposer
    settings = svc.helios.settings
    runs = RunStore.from_settings(settings)
    harvest = runs.load(run_id, "harvest") or {}
    profile = runs.load(run_id, "profile") or {}
    props = None
    if runs.load(run_id, "propose") is not None:
        props = Proposer(settings, runs=runs).load(run_id)
    ds_info = {d.table: d for d in props.datasets} if props else {}
    rel_info = {}
    if props:
        for r in props.relationships:
            el = dict(r.element)
            rel_info[(el["from"], el["from_column"], el["to"], el["to_column"])] = r
    nodes = []
    for t in harvest.get("tables", []):
        key = f"{t['database']}.{t['table']}"
        p = profile.get("tables", {}).get(key, {})
        d = ds_info.get(key)
        nodes.append({"id": key, "label": d.label if d else t["table"], "table": t["table"], "database": t["database"],
                      "kind": d.kind if d else _guess_kind(key, profile), "rows": t.get("row_count"),
                      "columns": [{"name": c["name"], "type": c["type"],
                                   "key": any(pk["column"] == c["name"] for pk in p.get("primary_keys", []))} for c in t["columns"]],
                      "description": d.description if d else "", "confidence": d.confidence if d else None,
                      "decision": d.decision if d else None, "layer": "physical"})
    edges = []
    seen = set()
    profile_rels = [(r, "verified") for r in profile.get("relationships", [])] + \
                   [(r, "suggested") for r in profile.get("suggested_relationships", [])]
    for r, status in profile_rels:
        k = (r["from"], r["from_column"], r["to"], r["to_column"])
        seen.add(k)
        pr = rel_info.get(k)
        el = dict(pr.element) if pr else r
        edges.append(_edge(k, el, profile, status, pr))
    for k, pr in rel_info.items():
        if k not in seen:
            edges.append(_edge(k, dict(pr.element), profile, "proposed", pr))
    return {"source": {"kind": "run", "id": run_id}, "nodes": nodes, "edges": edges}


def from_model(svc, model_id: str) -> dict[str, Any]:  # noqa: ANN001
    _, model = svc.helios.stores.models.load(model_id)
    nodes = [{"id": d.name, "label": d.name, "table": d.source, "database": d.source.split(".")[0], "kind": d.kind,
              "rows": None, "columns": [{"name": f.name, "type": f.datatype, "key": f.name in d.primary_key, "label": f.label}
                                        for f in d.fields.values()],
              "description": d.description, "confidence": None, "decision": "published", "layer": "semantic",
              "metrics": [m.name for m in model.metrics.values() if m.dataset == d.name]} for d in model.datasets.values()]
    edges = [{"id": r.name, "source": r.from_dataset, "target": r.to_dataset,
              "label": f"{','.join(r.from_columns)} → {','.join(r.to_columns)}", "status": "published",
              "confidence": r.confidence, "match_ratio": None, "origin": r.source, "decision": "published",
              "cardinality": "many_to_one", "kind": "technical"} for r in model.relationships.values()]
    return {"source": {"kind": "model", "id": model_id}, "nodes": nodes, "edges": edges}


def _edge(k: tuple, el: dict, profile: dict, status: str, pr) -> dict:  # noqa: ANN001
    from semantic_forge.services.review import _cardinality
    origin = "key scout" if el.get("scout") else {"profile": "profile", "llm_confirmed": "LLM confirmed",
                                                   "llm_rejected": "LLM rejected"}.get(el.get("source"), el.get("source") or "profile")
    return {"id": f"{k[0]}.{k[1]}->{k[2]}.{k[3]}", "source": k[0], "target": k[2], "label": f"{k[1]} → {k[3]}",
            "status": status, "confidence": pr.confidence if pr else el.get("confidence"),
            "match_ratio": el.get("match_ratio"), "distinct_values": el.get("distinct_values"), "unmatched": el.get("unmatched"),
            "origin": origin, "decision": pr.decision if pr else None, "cardinality": _cardinality(el, profile),
            "kind": "technical"}


def _guess_kind(key: str, profile: dict) -> str:
    rels = profile.get("relationships", []) + profile.get("suggested_relationships", [])
    outgoing = sum(1 for r in rels if r["from"] == key)
    incoming = sum(1 for r in rels if r["to"] == key)
    return "fact" if outgoing >= 1 and incoming == 0 else "dimension" if incoming else "other"
