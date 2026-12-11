"""Ontology studio and document intelligence APIs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from semantic_forge.api.deps import identity, require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services.container import Services
from semantic_forge.services.documents import DocumentError, DocumentService
from semantic_forge.services.ontology import OntologyError, OntologyService

router = APIRouter(prefix="/api", tags=["knowledge"])


def _wrap(fn):  # noqa: ANN001, ANN202
    try:
        return fn()
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except (OntologyError, DocumentError) as exc:
        raise HTTPException(422, str(exc)) from None


# ---------------------------------------------------------------------- ontology
@router.get("/ontology/versions")
def versions(_: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return OntologyService(svc).list()


@router.get("/ontology/versions/{vid}")
def version(vid: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return _wrap(lambda: OntologyService(svc).get(vid))


class VersionIn(BaseModel):
    schema_yaml: str = Field(min_length=10, max_length=2_000_000)
    mapping_yaml: str | None = Field(default=None, max_length=2_000_000)
    model_id: str | None = None
    notes: str = ""


@router.post("/ontology/validate")
def validate(body: VersionIn, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    o = OntologyService(svc)
    r = o.parse(body.schema_yaml, body.mapping_yaml, body.model_id)
    out = {"ok": r["ok"], "problems": r["problems"]}
    if "graph" in r:
        out["view"] = o.view(r["graph"], r.get("mapping"), o._model_doc(body.model_id) if body.model_id else None)
        out["content_hash"] = r["content_hash"]
    return out


@router.post("/ontology/versions")
def create(body: VersionIn, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return _wrap(lambda: OntologyService(svc).create(ident, schema_yaml=body.schema_yaml, mapping_yaml=body.mapping_yaml,
                                                     model_id=body.model_id, notes=body.notes, source="import"))


@router.post("/ontology/versions/{vid}/publish")
def publish(vid: str, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return _wrap(lambda: OntologyService(svc).publish(ident, vid))


@router.get("/ontology/diff")
def diff(a: str, b: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return _wrap(lambda: OntologyService(svc).diff(a, b))


@router.post("/ontology/propose/{model_id}")
def propose(model_id: str, ident: Identity = Depends(require(Role.MODELER)), svc: Services = Depends(services)) -> dict:
    return _wrap(lambda: OntologyService(svc).propose(ident, model_id))


class ApplyIn(BaseModel):
    accepted: list[dict]
    ontology: str | None = None


@router.post("/ontology/apply/{model_id}")
def apply(model_id: str, body: ApplyIn, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    if not body.accepted:
        raise HTTPException(422, "accept at least one proposal")
    return _wrap(lambda: OntologyService(svc).apply(ident, model_id, body.accepted, body.ontology))


# ---------------------------------------------------------------------- documents
@router.get("/documents/status")
def doc_status(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return DocumentService(svc).status()


@router.get("/documents/search")
def doc_search(q: str, limit: int = 10, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return _wrap(lambda: DocumentService(svc).search(ident, q, min(max(limit, 1), 50)))


class DocIn(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=500_000)
    doc_type: str = "Document"
    acl: list[str] = Field(default_factory=lambda: ["consumer"])


@router.post("/documents")
def doc_add(body: DocIn, ident: Identity = Depends(require(Role.MODELER)), svc: Services = Depends(services)) -> dict:
    ds = DocumentService(svc)
    if ds.adapter_name != "builtin":
        raise HTTPException(422, "uploads go to the built-in index; switch the document source to builtin first")
    bad = [r for r in body.acl if r not in Role._value2member_map_]
    if bad:
        raise HTTPException(422, f"unknown roles in acl: {bad}")
    ds.index().upsert([body.model_dump() | {"source": f"uploaded by {ident.username}", "updated": ""}])
    svc.audit.record(ident.username, "documents.added", target=body.id, details={"acl": body.acl})
    return {"id": body.id}


@router.delete("/documents/{doc_id}")
def doc_delete(doc_id: str, ident: Identity = Depends(require(Role.MODELER)), svc: Services = Depends(services)) -> dict:
    if not DocumentService(svc).index().delete(doc_id):
        raise HTTPException(404, "no such document")
    svc.audit.record(ident.username, "documents.deleted", target=doc_id)
    return {"deleted": doc_id}
