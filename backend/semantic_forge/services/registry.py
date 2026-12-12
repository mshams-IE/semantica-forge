"""Semantic model registry on Helios's registry and artifact store.

Revisions are Helios's immutable, content-addressed Ossie artifacts; the *active* revision
is Helios's activation log (what queries and agents use). Rollback is a new activation of
an earlier revision, recorded with who did it, never a rewrite.
"""
from __future__ import annotations

import json
from datetime import datetime, UTC
from typing import Any

import yaml


class RegistryError(ValueError):
    pass


def _store(svc):  # noqa: ANN001, ANN202
    from helios_cortex.artifacts import ArtifactStore
    return ArtifactStore.from_settings(svc.helios.settings)


def models(svc) -> list[dict]:  # noqa: ANN001
    from semantic_forge.services.estate import published_models
    return published_models(svc.helios)


def revisions(svc, model_id: str) -> dict[str, Any]:  # noqa: ANN001
    reg = svc.helios.registry()
    rm = reg.registered_model(model_id)
    if rm is None or rm.status == "moved-to-demo":
        raise RegistryError(f"no model {model_id!r}")
    store = _store(svc)
    active = store.active_revision(model_id)
    acts = store.activations(model_id)
    revs = []
    for r in sorted(reg.semantic_revisions(model_id), key=lambda r: r.published_at, reverse=True):
        manifest = _manifest(store, model_id, r.id)
        revs.append({"id": r.id, "published_at": r.published_at.isoformat(), "published_by": r.published_by,
                     "ossie_version": r.ossie_version, "size_bytes": r.size_bytes, "discovery_run_id": r.discovery_run_id,
                     "source": manifest.get("source") or ("discovery" if r.discovery_run_id else "unknown"),
                     "counts": {k: manifest.get(k) for k in ("datasets", "relationships", "metrics") if manifest.get(k) is not None},
                     "active": bool(active and active.revision_id == r.id)})
    return {"model": {"id": rm.id, "name": rm.model.name, "description": rm.model.description, "status": rm.status,
                      "data_sources": [d.data_source_id for d in rm.model.data_sources]},
            "active": active.revision_id if active else None, "active_sequence": active.sequence if active else None,
            "revisions": revs,
            "activations": [{"revision_id": a.revision_id, "sequence": a.sequence, "at": a.activated_at, "by": a.activated_by,
                             "previous": a.previous_revision_id} for a in acts]}


def _manifest(store, model_id: str, revision_id: str) -> dict:  # noqa: ANN001
    try:
        key = store._revision_key(model_id, revision_id, "manifest.json")
        return json.loads(store.storage.read_bytes(key))
    except Exception:  # noqa: BLE001 - older revisions may lack fields
        return {}


def document(svc, model_id: str, revision_id: str | None = None, fmt: str = "yaml") -> str:  # noqa: ANN001
    store = _store(svc)
    if revision_id is None:
        active = store.active_revision(model_id)
        if not active:
            raise RegistryError(f"model {model_id!r} has no active revision")
        revision_id = active.revision_id
    try:
        return store.read_revision(model_id, revision_id, "json" if fmt == "json" else "yaml")
    except FileNotFoundError:
        raise RegistryError(f"revision {revision_id!r} of {model_id!r} does not exist") from None


def validate(doc: dict) -> dict[str, Any]:
    from helios_cortex.ossie.format import validate as ossie_validate
    from helios_cortex.ossie.model import SemanticModel
    try:
        errors = ossie_validate(doc)
    except (KeyError, TypeError, AttributeError, IndexError):
        # Helios's referential checks assume a schema-shaped document; report the schema errors instead
        import jsonschema
        from helios_cortex.ossie.format import SCHEMA_PATH
        with open(SCHEMA_PATH) as fh:
            schema = json.load(fh)
        errors = [f"schema: {e.json_path}: {e.message}" for e in jsonschema.Draft202012Validator(schema).iter_errors(doc)] or ["not an Ossie document"]
    warnings: list[str] = []
    if not errors:
        try:
            m = SemanticModel(doc)
            for name, d in m.datasets.items():
                if not d.description.strip():
                    warnings.append(f"dataset {name}: no description")
                undescribed = [f.name for f in d.fields.values() if not (f.description or "").strip()]
                if undescribed:
                    warnings.append(f"dataset {name}: {len(undescribed)} field(s) without a description")
                if d.kind == "fact" and not any(r for r in m.relationships.values() if name in (r.from_dataset, r.to_dataset)):
                    warnings.append(f"fact {name}: no relationships, so no dimension can slice it")
            if not m.metrics:
                warnings.append("no metrics: consumers can only query raw measures")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Helios cannot load the model: {exc}")
    return {"valid": not errors, "errors": errors, "warnings": warnings}


def diff(svc, model_id: str, a: str, b: str) -> dict[str, Any]:  # noqa: ANN001
    da = json.loads(document(svc, model_id, a, "json"))
    db = json.loads(document(svc, model_id, b, "json"))
    return diff_docs(da, db)


def diff_docs(a: dict, b: dict) -> dict[str, Any]:
    def by(items: list, key: str = "name") -> dict:
        return {i[key]: i for i in items or []}

    def expr(x: dict) -> str | None:
        try:
            return x["expression"]["dialects"][0]["expression"]
        except (KeyError, IndexError, TypeError):
            return None

    out: dict[str, Any] = {"datasets": {"added": [], "removed": [], "changed": []}, "fields": {"added": [], "removed": [], "changed": []},
                           "relationships": {"added": [], "removed": [], "changed": []}, "metrics": {"added": [], "removed": [], "changed": []}}
    A, B = by(a.get("datasets", [])), by(b.get("datasets", []))
    out["datasets"]["added"] = sorted(set(B) - set(A))
    out["datasets"]["removed"] = sorted(set(A) - set(B))
    for name in sorted(set(A) & set(B)):
        ch = {k: [A[name].get(k), B[name].get(k)] for k in ("description", "source", "primary_key") if A[name].get(k) != B[name].get(k)}
        if ch:
            out["datasets"]["changed"].append({"name": name, "changes": ch})
        fa, fb = by(A[name].get("fields", [])), by(B[name].get("fields", []))
        out["fields"]["added"] += [f"{name}.{f}" for f in sorted(set(fb) - set(fa))]
        out["fields"]["removed"] += [f"{name}.{f}" for f in sorted(set(fa) - set(fb))]
        for f in sorted(set(fa) & set(fb)):
            ch = {k: [fa[f].get(k), fb[f].get(k)] for k in ("label", "description", "datatype") if fa[f].get(k) != fb[f].get(k)}
            if expr(fa[f]) != expr(fb[f]):
                ch["expression"] = [expr(fa[f]), expr(fb[f])]
            if ch:
                out["fields"]["changed"].append({"name": f"{name}.{f}", "changes": ch})
    for name in sorted(set(B) - set(A)):
        out["fields"]["added"] += [f"{name}.{f['name']}" for f in B[name].get("fields", [])]
    RA, RB = by(a.get("relationships", [])), by(b.get("relationships", []))
    out["relationships"]["added"] = sorted(set(RB) - set(RA))
    out["relationships"]["removed"] = sorted(set(RA) - set(RB))
    MA, MB = by(a.get("metrics", [])), by(b.get("metrics", []))
    out["metrics"]["added"] = sorted(set(MB) - set(MA))
    out["metrics"]["removed"] = sorted(set(MA) - set(MB))
    for m in sorted(set(MA) & set(MB)):
        ch = {}
        if expr(MA[m]) != expr(MB[m]):
            ch["expression"] = [expr(MA[m]), expr(MB[m])]
        if MA[m].get("description") != MB[m].get("description"):
            ch["description"] = [MA[m].get("description"), MB[m].get("description")]
        if ch:
            out["metrics"]["changed"].append({"name": m, "changes": ch})
    out["summary"] = {k: {kk: len(vv) for kk, vv in v.items()} for k, v in out.items()}
    return out


def activate(svc, model_id: str, revision_id: str, *, expected_sequence: int | None, actor: str) -> dict:  # noqa: ANN001
    from helios_cortex.artifacts import ActivationConflict, ArtifactError
    store = _store(svc)
    try:
        act = store.activate(model_id, revision_id, expected_sequence=expected_sequence, activated_by=actor)
    except ActivationConflict as exc:
        raise RegistryError(f"conflict: {exc}") from None
    except ArtifactError as exc:
        raise RegistryError(str(exc)) from None
    # keep the human-readable published/ copy in step with what is active
    text = store.read_revision(model_id, revision_id, "yaml")
    store.storage.write_bytes(store._stage_key(model_id, "published", "semantic.ossie.yaml"), text.encode())
    store.write_json(model_id, "published", "semantic.ossie.json", json.loads(store.read_revision(model_id, revision_id, "json")),
                     embed_model_id=False)
    svc.helios.reload()
    return {"model_id": model_id, "revision_id": act.revision_id, "sequence": act.sequence, "previous": act.previous_revision_id}


def import_model(svc, *, text: str, model_id: str, name: str, data_source_id: str, actor: str) -> dict:  # noqa: ANN001
    """Publish an Ossie document (YAML or JSON) from elsewhere as a new revision of a model."""
    from helios_cortex.domain import DataSourceReference, Model
    from helios_cortex.ossie import dump_yaml
    from helios_cortex.registry import SemanticRevision
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RegistryError(f"not valid YAML or JSON: {exc}") from None
    if not isinstance(doc, dict):
        raise RegistryError("the file is not an Ossie document")
    doc["name"] = model_id                     # Helios keys revisions by the document's name
    check = validate(doc)
    if not check["valid"]:
        raise RegistryError("invalid Ossie: " + "; ".join(check["errors"][:8]))
    reg = svc.helios.registry()
    if reg.data_source(data_source_id) is None:
        raise RegistryError(f"no data source {data_source_id!r}")
    existing = reg.registered_model(model_id)
    reg.save_model(Model(model_id, name or model_id, (DataSourceReference(data_source_id),), description=doc.get("description", "")[:2000]),
                   status="published", created_by=existing.created_by if existing else actor)
    published_at = datetime.now(UTC)
    manifest: dict[str, Any] = {"model_id": model_id, "run_id": None, "published_at": published_at.isoformat(), "published_by": actor,
                                "datasets": len(doc.get("datasets", [])), "relationships": len(doc.get("relationships", [])),
                                "metrics": len(doc.get("metrics", [])), "source": "import"}
    store = _store(svc)
    store.write_published_ossie(model_id, doc, dump_yaml(doc), manifest, activated_by=actor)
    reg.save_semantic_revision(SemanticRevision(id=manifest["revision_id"], model_id=model_id, sha256=manifest["sha256"],
                                                artifact_path=manifest["path"], published_at=published_at, size_bytes=manifest["size_bytes"],
                                                ossie_version=manifest.get("ossie_version"), published_by=actor))
    svc.helios.reload()
    return {"model_id": model_id, "revision": manifest["revision_id"], "warnings": check["warnings"]}
