from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from semantic_forge.api.deps import identity, require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services import registry
from semantic_forge.services.container import Services
from semantic_forge.services.products import ProductConflict, ProductError, ProductService

router = APIRouter(prefix="/api", tags=["registry", "products"])
builder = require(Role.MODELER, Role.REVIEWER)
reviewer = require(Role.REVIEWER)


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, ProductConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, PermissionError):
        return HTTPException(403, str(exc))
    return HTTPException(422, str(exc))


# ---------------------------------------------------------------------------- model registry
@router.get("/registry/models")
def reg_models(_: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    out = registry.models(svc)
    products = ProductService(svc).list()
    for m in out:
        m["products"] = [{"id": p["id"], "name": p["name"], "status": p["status"]} for p in products if p["model_id"] == m["id"]]
    return out


@router.get("/registry/models/{model_id}")
def reg_model(model_id: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return registry.revisions(svc, model_id)
    except registry.RegistryError as exc:
        raise HTTPException(404, str(exc)) from None


@router.get("/registry/models/{model_id}/document")
def reg_document(model_id: str, revision: str | None = None, format: str = "yaml", download: bool = False,
                 _: Identity = Depends(identity), svc: Services = Depends(services)) -> Response:
    try:
        text = registry.document(svc, model_id, revision, "json" if format == "json" else "yaml")
    except registry.RegistryError as exc:
        raise HTTPException(404, str(exc)) from None
    media = "application/json" if format == "json" else "application/yaml"
    headers = {"Content-Disposition": f'attachment; filename="{model_id}-{(revision or "active")[:12]}.ossie.{format}"'} if download else {}
    return Response(text, media_type=media, headers=headers)


@router.get("/registry/models/{model_id}/validate")
def reg_validate(model_id: str, revision: str | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    import json
    try:
        return registry.validate(json.loads(registry.document(svc, model_id, revision, "json")))
    except registry.RegistryError as exc:
        raise HTTPException(404, str(exc)) from None


@router.get("/registry/models/{model_id}/diff")
def reg_diff(model_id: str, a: str, b: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return registry.diff(svc, model_id, a, b)
    except registry.RegistryError as exc:
        raise HTTPException(404, str(exc)) from None


class ActivateIn(BaseModel):
    revision_id: str
    expected_sequence: int | None = None


@router.post("/registry/models/{model_id}/activate")
def reg_activate(model_id: str, body: ActivateIn, ident: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    try:
        out = registry.activate(svc, model_id, body.revision_id, expected_sequence=body.expected_sequence, actor=ident.username)
    except registry.RegistryError as exc:
        raise HTTPException(409 if "conflict" in str(exc) else 422, str(exc)) from None
    svc.audit.record(ident.username, "model.activate", target=model_id, details=out)
    return out


class ImportIn(BaseModel):
    text: str = Field(min_length=10, max_length=5_000_000)
    model_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,62}$")
    name: str = ""
    data_source_id: str


@router.post("/registry/import")
def reg_import(body: ImportIn, ident: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    try:
        out = registry.import_model(svc, text=body.text, model_id=body.model_id, name=body.name, data_source_id=body.data_source_id, actor=ident.username)
    except registry.RegistryError as exc:
        svc.audit.record(ident.username, "model.import", target=body.model_id, outcome="error", details={"error": str(exc)[:300]})
        raise HTTPException(422, str(exc)) from None
    svc.audit.record(ident.username, "model.import", target=body.model_id, details={"revision": out["revision"]})
    return out


# ---------------------------------------------------------------------------- data products
class ProductIn(BaseModel):
    id: str
    name: str = ""
    model_id: str
    domain: str = ""
    owner: str = ""
    steward: str = ""
    purpose: str = ""
    datasets: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class ProductPatch(BaseModel):
    row_version: int
    name: str | None = None
    domain: str | None = None
    owner: str | None = None
    steward: str | None = None
    spec: dict | None = None


class TransitionIn(BaseModel):
    row_version: int
    to: str
    note: str = ""


class VersionIn(BaseModel):
    row_version: int


class CloneIn(BaseModel):
    id: str
    name: str = ""


@router.get("/products")
def products(q: str | None = None, status: str | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return ProductService(svc).list(q=q, status=status)


@router.get("/catalog")
def catalog(q: str | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return ProductService(svc).catalog(q)


@router.post("/products")
def create_product(body: ProductIn, ident: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).create(ident, body.model_dump())
    except (ProductError, ProductConflict) as exc:
        raise _err(exc) from None


class FromAnswerIn(BaseModel):
    trace_id: str


@router.post("/products/from-answer")
def product_from_answer(body: FromAnswerIn, ident: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    """One click from an answered question to a prefilled draft data product."""
    try:
        return ProductService(svc).from_answer(ident, body.trace_id)
    except (ProductError, ProductConflict) as exc:
        raise _err(exc) from None


@router.get("/products/{pid}")
def get_product(pid: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).get(pid)
    except ProductError as exc:
        raise HTTPException(404, str(exc)) from None


@router.patch("/products/{pid}")
def patch_product(pid: str, body: ProductPatch, ident: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    changes = {k: v for k, v in body.model_dump(exclude={"row_version"}).items() if v is not None}
    try:
        return ProductService(svc).update(ident, pid, body.row_version, changes)
    except (ProductError, ProductConflict) as exc:
        raise _err(exc) from None


@router.post("/products/{pid}/transition")
def transition(pid: str, body: TransitionIn, ident: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).transition(ident, pid, body.row_version, body.to, body.note)
    except (ProductError, ProductConflict, PermissionError) as exc:
        raise _err(exc) from None


@router.post("/products/{pid}/new-version")
def new_version(pid: str, body: VersionIn, ident: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).new_version(ident, pid, body.row_version)
    except (ProductError, ProductConflict) as exc:
        raise _err(exc) from None


@router.post("/products/{pid}/clone")
def clone(pid: str, body: CloneIn, ident: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).clone(ident, pid, body.id, body.name)
    except (ProductError, ProductConflict) as exc:
        raise _err(exc) from None


@router.get("/products/{pid}/compare")
def compare(pid: str, a: int, b: int, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).compare(pid, a, b)
    except ProductError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/products/{pid}/contract")
def contract(pid: str, format: str = "yaml", version: int | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> Response:
    import json

    import yaml as _yaml
    from sqlalchemy import select

    from semantic_forge.db import DataProductVersion
    ps = ProductService(svc)
    try:
        p = ps.get(pid)
    except ProductError as exc:
        raise HTTPException(404, str(exc)) from None
    if version is not None:
        with svc.db.session() as s:
            v = s.scalars(select(DataProductVersion).where(DataProductVersion.product_id == pid, DataProductVersion.version == version)).first()
            if not v:
                raise HTTPException(404, "no such published version")
            text = v.contract
    else:
        text = p["contract"]["yaml"]
    if format == "json":
        text, media = json.dumps(_yaml.safe_load(text), indent=2), "application/json"
    else:
        media = "application/yaml"
    return Response(text, media_type=media, headers={"Content-Disposition": f'attachment; filename="{pid}-v{version or p["version"]}.odcs.{format}"'})


@router.get("/products/{pid}/materialization")
def materialization(pid: str, _: Identity = Depends(builder), svc: Services = Depends(services)) -> dict:
    try:
        return ProductService(svc).materialization_preview(pid)
    except ProductError as exc:
        raise HTTPException(404, str(exc)) from None
