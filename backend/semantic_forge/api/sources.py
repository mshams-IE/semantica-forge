from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from semantic_forge.api.deps import identity, require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.security.redaction import scrub_text
from semantic_forge.services import estate, topology
from semantic_forge.services.container import Services

router = APIRouter(prefix="/api", tags=["sources"])
modeler = require(Role.MODELER, Role.REVIEWER)
_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_\-$]{0,127}$")


def _ident_ok(name: str) -> str:
    if not _NAME.match(name):
        raise HTTPException(422, f"invalid name {name!r}")
    return name


@router.get("/sources")
def sources(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    s = svc.helios.settings
    reg = svc.helios.registry()
    conns = [{"name": n, "engine": c.engine, "identity": c.identity.value, "demo": n.startswith("demo_")}
             for n, c in s.connections.items()]
    return {"connections": conns,
            "data_sources": [{"id": d.id, "name": d.name, "engine": d.connector, "connection": d.connection_ref,
                              "description": d.description, "demo": d.id.startswith("demo_")} for d in reg.data_sources()],
            "catalog": (s.catalog().catalog if s.catalog() else None)}


class SourceIn(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,62}$")
    name: str = Field(min_length=1, max_length=200)
    connection: str = Field(min_length=1, max_length=128)
    description: str = ""


@router.post("/sources")
def register_source(body: SourceIn, ident: Identity = Depends(require()), svc: Services = Depends(services)) -> dict:
    from helios_cortex.domain import DataSource
    s = svc.helios.settings
    if body.connection not in s.connections:
        raise HTTPException(422, f"no connection named {body.connection!r}")
    if body.id.startswith("demo_"):
        raise HTTPException(422, "the demo_ prefix is reserved for demo packs")
    ds = svc.helios.registry().save_data_source(DataSource(body.id, body.name, s.connections[body.connection].engine,
                                                           body.connection, description=body.description, updated_by=ident.username))
    svc.audit.record(ident.username, "sources.register", target=ds.id, details={"connection": body.connection})
    return {"id": ds.id}


def _engine(svc: Services, connection: str):
    eng = svc.helios.engine(connection)
    if eng is None:
        raise HTTPException(404, f"no connection named {connection!r}")
    return eng


@router.get("/sources/{connection}/databases")
def databases(connection: str, _: Identity = Depends(modeler), svc: Services = Depends(services)) -> list[str]:
    try:
        return _engine(svc, connection).databases()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, scrub_text(f"{type(exc).__name__}: {exc}")[:400]) from None


@router.get("/sources/{connection}/tables")
def tables(connection: str, database: str, _: Identity = Depends(modeler), svc: Services = Depends(services)) -> list[str]:
    try:
        return _engine(svc, connection).tables(_ident_ok(database))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, scrub_text(f"{type(exc).__name__}: {exc}")[:400]) from None


@router.get("/sources/{connection}/columns")
def columns(connection: str, database: str, table: str, _: Identity = Depends(modeler), svc: Services = Depends(services)) -> list[dict]:
    try:
        return _engine(svc, connection).columns(_ident_ok(database), _ident_ok(table))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, scrub_text(f"{type(exc).__name__}: {exc}")[:400]) from None


@router.get("/models")
def models(_: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return estate.published_models(svc.helios)


@router.get("/overview")
def overview(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return estate.overview(svc)


@router.get("/jobs")
def jobs(kind: str | None = None, _: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return svc.jobs.list(kind)


@router.get("/jobs/{job_id}")
def job(job_id: str, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    j = svc.jobs.get(job_id)
    if not j:
        raise HTTPException(404, "no such job")
    return j


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: str, ident: Identity = Depends(modeler), svc: Services = Depends(services)) -> dict:
    ok = svc.jobs.cancel(job_id)
    svc.audit.record(ident.username, "jobs.cancel", target=job_id, outcome="ok" if ok else "error")
    return {"cancelled": ok}


# ---------------------------------------------------------------------------- demo packs
@router.get("/demo/packs")
def demo_packs(_: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    from semantic_forge.demo import packs
    installed = set(packs.installed_ids(svc.config))
    return [p | {"installed": p["id"] in installed, "workspace": "demo"} for p in packs.available()]


@router.post("/demo/packs/{pack_id}/install")
def install_pack(pack_id: str, rebuild: bool = False, ident: Identity = Depends(require()), svc: Services = Depends(services)) -> dict:
    from semantic_forge.demo import packs
    if pack_id not in packs.PACKS:
        raise HTTPException(404, f"no demo pack {pack_id!r}")
    if svc.workspace != "demo":
        raise HTTPException(409, "demo packs install into the Demo workspace: switch to Demo first")

    def run(ctx, params):
        ctx.progress("build", 0.1, f"Generating synthetic data for {pack_id}")
        out = packs.install_all(svc, pack_id, ident.username, rebuild=params.get("rebuild", False))
        ctx.progress("publish", 0.9, f"Published curated model {out['model']} revision {out['revision']}")
        svc.audit.record(ident.username, "demo.install", target=pack_id, details={"revision": out["revision"]})
        return out

    job_id = svc.jobs.submit("demo.install", {"pack": pack_id, "rebuild": rebuild}, ident.username, run)
    return {"job": job_id}


@router.get("/connections")
def connections(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return topology.topology(svc)
