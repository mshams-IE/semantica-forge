"""The semantic estate, computed from real state: Helios's registry and published models,
and Semantic Forge's own jobs and audit trail. Nothing here is a stored or invented number."""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)


def published_models(runtime) -> list[dict[str, Any]]:
    reg = runtime.registry()
    stores = runtime.stores
    out = []
    for rm in reg.models():
        if rm.status == "moved-to-demo":           # a demo pack moved to the Demo workspace; its rows stay as history
            continue
        entry: dict[str, Any] = {"id": rm.id, "name": rm.model.name, "status": rm.status,
                                 "description": rm.model.description, "updated_at": rm.updated_at.isoformat(),
                                 "data_sources": [r.data_source_id for r in rm.model.data_sources]}
        revs = reg.semantic_revisions(rm.id)
        entry["revisions"] = len(revs)
        latest = reg.latest_semantic_revision(rm.id)
        if latest:
            entry["latest_revision"] = {"id": latest.id, "published_at": latest.published_at.isoformat(),
                                        "published_by": latest.published_by, "ossie_version": latest.ossie_version}
        if rm.status == "published" and latest:
            try:
                _, model = stores.models.load(rm.id)
                fields = [f for d in model.datasets.values() for f in d.fields.values()]
                described = [f for f in fields if (f.description or "").strip()]
                entry["counts"] = {
                    "datasets": len(model.datasets), "facts": sum(1 for d in model.datasets.values() if d.kind == "fact"),
                    "fields": len(fields), "described_fields": len(described),
                    "relationships": len(model.relationships), "metrics": len(model.metrics),
                    "synonyms": sum(len(f.synonyms) for f in fields),
                }
            except Exception as exc:  # noqa: BLE001
                entry["error"] = f"{type(exc).__name__}: {exc}"
        out.append(entry)
    return out


def semantic_coverage(described_fields: int, fields: int) -> float | None:
    """The one definition used everywhere: the share of fields that carry an approved business description."""
    return round(described_fields / fields, 4) if fields else None


def overview(svc) -> dict[str, Any]:
    runtime = svc.helios
    result: dict[str, Any] = {"mode": svc.app.mode.value, "helios_error": runtime.last_error}
    try:
        reg = runtime.registry()
        sources = reg.data_sources()
        models = published_models(runtime)
    except Exception as exc:  # noqa: BLE001
        result.update({"available": False, "error": str(exc)})
        return result
    published = [m for m in models if m["status"] == "published" and "counts" in m]
    tot = {k: sum(m["counts"][k] for m in published) for k in ("datasets", "facts", "fields", "described_fields", "relationships", "metrics", "synonyms")}
    result.update({
        "available": True,
        "data_sources": [{"id": s.id, "name": s.name, "engine": s.connector, "connection": s.connection_ref,
                          "demo": s.id.startswith("demo_")} for s in sources],
        "models": models,
        "totals": {**tot, "published_models": len(published), "models": len(models),
                   "revisions": sum(m["revisions"] for m in models)},
        "semantic_coverage": semantic_coverage(tot["described_fields"], tot["fields"]),
        "products": _products(svc),
        "jobs": svc.jobs.list(limit=8),
        "exceptions": [e for e in svc.audit.recent(200) if e["outcome"] in ("denied", "error")][:8],
        "activity": svc.audit.recent(12),
        "query_stats": {"total": svc.audit.counts("helios.run_query"), "denied": svc.audit.counts("helios.run_query", "denied"),
                        "errors": svc.audit.counts("helios.run_query", "error")},
    })
    return result


def _products(svc) -> dict[str, int]:  # noqa: ANN001
    from semantic_forge.services.products import ProductService
    items = ProductService(svc).list()
    return {"total": len(items), "published": sum(1 for p in items if p["status"] in ("published", "active")),
            "active": sum(1 for p in items if p["status"] == "active"), "in_review": sum(1 for p in items if p["status"] in ("review", "approved"))}
