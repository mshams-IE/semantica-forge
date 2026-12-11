"""Governance and trust API."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from semantic_forge.api.deps import identity, require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services.container import Services
from semantic_forge.services.governance import GovernanceService
from semantic_forge.services.governed_sql import GovernedSQLDenied
from semantic_forge.services.products import ProductError

router = APIRouter(prefix="/api/governance", tags=["governance"])
reviewer = require(Role.REVIEWER, Role.MODELER)


@router.get("/overview")
def overview(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return GovernanceService(svc).overview()


@router.get("/checks")
def checks(kind: str | None = None, target: str | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return GovernanceService(svc).history(kind, target, 100)


@router.get("/checks/{cid}")
def check(cid: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return GovernanceService(svc).get(cid)
    except KeyError:
        raise HTTPException(404, "no such check") from None


class EvalIn(BaseModel):
    suite: str
    baseline: bool = True


@router.post("/evaluations")
def evaluate(body: EvalIn, ident: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    gs = GovernanceService(svc)
    try:
        gs._suite(body.suite)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None

    def run(ctx, params):  # noqa: ANN001, ANN202
        out = gs.evaluate(ident, body.suite, body.baseline, progress=lambda f, m: ctx.progress("evaluate", f, m))
        return {"check": out["id"], "status": out["status"]}
    return {"job": svc.jobs.submit("governance.evaluate", {"suite": body.suite}, ident.username, run)}


@router.post("/drift/{model_id}")
def drift(model_id: str, ident: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    try:
        return GovernanceService(svc).drift(ident, model_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None


@router.post("/quality/{product_id}")
def quality(product_id: str, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return GovernanceService(svc).quality(ident, product_id)
    except ProductError as exc:
        raise HTTPException(404, str(exc)) from None
    except GovernedSQLDenied as exc:
        raise HTTPException(403, str(exc)) from None


@router.get("/traces")
def traces(status: str | None = None, channel: str | None = None, _: Identity = Depends(reviewer), svc: Services = Depends(services)) -> dict:
    return GovernanceService(svc).traces(status, channel)


@router.get("/approvals")
def approvals(_: Identity = Depends(reviewer), svc: Services = Depends(services)) -> list[dict]:
    return GovernanceService(svc).approvals()


@router.post("/retention/run")
def retention(ident: Identity = Depends(require(Role.ADMIN)), svc: Services = Depends(services)) -> dict:
    return GovernanceService(svc).prune(ident.username)


@router.post("/backup")
def backup(ident: Identity = Depends(require(Role.ADMIN)), svc: Services = Depends(services)) -> FileResponse:
    from semantic_forge.services import backup as b
    path = b.create(svc, ident.username)
    return FileResponse(path, media_type="application/zip", filename=path.name)
