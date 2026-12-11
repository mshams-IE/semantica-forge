from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from semantic_forge.api.deps import identity, require, services
from semantic_forge.db import QueryTrace
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services.ask import AskService
from semantic_forge.services.container import Services

router = APIRouter(prefix="/api", tags=["ask"])


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    model: str | None = None
    product: str | None = None


@router.post("/ask")
def ask(body: AskIn, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return AskService(svc).ask(ident, body.question, model=body.model, product=body.product)


@router.get("/ask/suggestions")
def suggestions(_: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    """Reference questions shipped with installed demo packs, and the planner in use."""
    import json

    from semantic_forge.demo import packs
    out = []
    for pid in svc.config.ui_values().get(packs.INSTALLED_KEY) or []:
        f = svc.app.demo_dir / f"{pid}-suite.json"
        if f.exists():
            out += [{"model": pid, "question": q["question"]} for q in json.loads(f.read_text())["questions"]]
    return out


def _trace(t: QueryTrace, full: bool = False) -> dict:
    d = {"id": t.id, "actor": t.actor, "channel": t.channel, "question": t.question, "model": t.model_id, "revision": t.revision,
         "product": t.product_id, "status": t.status, "planner": t.planner, "rows": t.row_count, "ms": t.duration_ms, "at": t.at.isoformat()}
    if full:
        d.update(plan=t.plan, sql=t.sql, steps=t.steps, answer=t.answer)
    return d


@router.get("/traces")
def traces(limit: int = 100, mine: bool = False, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    """Everyone sees their own traces; reviewers and admins see all of them."""
    with svc.db.session() as s:
        q = select(QueryTrace).order_by(desc(QueryTrace.at)).limit(min(limit, 1000))
        if mine or not ident.has(Role.REVIEWER):
            q = q.where(QueryTrace.actor == ident.username)
        return [_trace(t) for t in s.scalars(q)]


@router.get("/traces/{tid}")
def trace(tid: str, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    with svc.db.session() as s:
        t = s.get(QueryTrace, tid)
        if not t or (t.actor != ident.username and not ident.has(Role.REVIEWER)):
            raise HTTPException(404, "no such trace")
        return _trace(t, full=True)


_ = require
