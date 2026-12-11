from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from semantic_forge.api.deps import identity, require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services import explorer
from semantic_forge.services.container import Services
from semantic_forge.services.discovery import DiscoveryInputError, DiscoveryService
from semantic_forge.services.review import ReviewConflict, ReviewError, ReviewService

router = APIRouter(prefix="/api", tags=["discovery"])
modeler = require(Role.MODELER)
reviewer = require(Role.REVIEWER)
any_builder = require(Role.MODELER, Role.REVIEWER)


class StartIn(BaseModel):
    data_source_id: str = Field(min_length=1, max_length=128)
    databases: list[str] = Field(default_factory=list, max_length=20)
    tables: list[str] = Field(default_factory=list, max_length=2000)
    model_id: str = Field(min_length=2, max_length=63)
    model_name: str = Field(default="", max_length=200)
    objective: str = Field(default="", max_length=4000)
    domain: str = Field(default="", max_length=200)
    allow_large: bool = False


class ResumeIn(BaseModel):
    allow_large: bool | None = None
    exclude: list[str] = Field(default_factory=list)


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, ReviewConflict):
        return HTTPException(409, {"message": str(exc), "current_version": exc.current})
    return HTTPException(422, str(exc))


@router.get("/discovery/status")
def status(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    d = DiscoveryService(svc)
    return {"llm_ready": d.llm_ready(), "llm": {"provider": svc.helios.settings.llm.provider, "model": svc.helios.settings.llm.model},
            "max_tables": svc.config.policy("policy.discovery.max_tables"),
            "max_profile_rows": svc.config.policy("policy.discovery.max_profile_rows")}


@router.get("/discovery/runs")
def runs(_: Identity = Depends(any_builder), svc: Services = Depends(services)) -> list[dict]:
    return DiscoveryService(svc).list()


@router.post("/discovery/runs")
def start(body: StartIn, ident: Identity = Depends(modeler), svc: Services = Depends(services)) -> dict:
    try:
        return DiscoveryService(svc).start(ident, **body.model_dump())
    except DiscoveryInputError as exc:
        raise _err(exc) from None


@router.get("/discovery/runs/{run_id}")
def get_run(run_id: str, _: Identity = Depends(any_builder), svc: Services = Depends(services)) -> dict:
    r = DiscoveryService(svc).get(run_id)
    if not r:
        raise HTTPException(404, "no such run")
    return r


@router.post("/discovery/runs/{run_id}/resume")
def resume(run_id: str, body: ResumeIn, ident: Identity = Depends(modeler), svc: Services = Depends(services)) -> dict:
    try:
        return DiscoveryService(svc).resume(ident, run_id, allow_large=body.allow_large, exclude=body.exclude)
    except DiscoveryInputError as exc:
        raise _err(exc) from None


@router.get("/explorer/graph")
def graph(run: str | None = None, model: str | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        if run:
            return explorer.from_run(svc, run)
        if model:
            return explorer.from_model(svc, model)
    except (KeyError, FileNotFoundError, LookupError) as exc:
        raise HTTPException(404, f"not found: {exc}") from None
    raise HTTPException(422, "give run= or model=")


# ---------------------------------------------------------------------------- review
class Decision(BaseModel):
    section: str
    id: str
    decision: str
    note: str | None = None
    overrides: dict | None = None


class DecideIn(BaseModel):
    version: int
    decisions: list[Decision] = Field(min_length=1, max_length=2000)


class VersionIn(BaseModel):
    version: int
    threshold: float | None = None


class RegenerateIn(BaseModel):
    version: int
    table: str
    context: str = Field(default="", max_length=2000)


@router.get("/review/{run_id}")
def review_state(run_id: str, _: Identity = Depends(any_builder), svc: Services = Depends(services)) -> dict:
    try:
        return ReviewService(svc).state(run_id)
    except ReviewError as exc:
        raise _err(exc) from None


@router.post("/review/{run_id}/decisions")
def decide(run_id: str, body: DecideIn, ident: Identity = Depends(any_builder), svc: Services = Depends(services)) -> dict:
    # Modelers may edit and draft; accept/reject is a reviewer's call.
    if any(d.decision in ("accept", "reject") for d in body.decisions) and not ident.has(Role.REVIEWER):
        raise HTTPException(403, "accepting or rejecting needs the reviewer role")
    try:
        return ReviewService(svc).decide(ident, run_id, body.version, [d.model_dump() for d in body.decisions])
    except (ReviewError, ReviewConflict) as exc:
        raise _err(exc) from None


@router.post("/review/{run_id}/bulk-accept")
def bulk(run_id: str, body: VersionIn, ident: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    try:
        return ReviewService(svc).bulk_accept(ident, run_id, body.version, body.threshold)
    except (ReviewError, ReviewConflict) as exc:
        raise _err(exc) from None


@router.post("/review/{run_id}/regenerate")
def regenerate(run_id: str, body: RegenerateIn, ident: Identity = Depends(any_builder), svc: Services = Depends(services)) -> dict:
    if not DiscoveryService(svc).llm_ready():
        raise HTTPException(422, "regeneration needs an LLM; configure one in Admin and settings")
    try:
        return ReviewService(svc).regenerate(ident, run_id, body.version, body.table, body.context)
    except (ReviewError, ReviewConflict) as exc:
        raise _err(exc) from None


@router.post("/review/{run_id}/publish")
def publish(run_id: str, body: VersionIn, ident: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    try:
        return ReviewService(svc).publish(ident, run_id, body.version)
    except (ReviewError, ReviewConflict) as exc:
        raise _err(exc) from None
