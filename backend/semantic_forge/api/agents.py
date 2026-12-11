"""Agent Integration Center API: tokens, tool catalog, tester, connection snippets, activity."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from semantic_forge.api.deps import identity, require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services.container import Services
from semantic_forge.services.mcp_server import McpService, ToolDenied
from semantic_forge.services.tokens import TokenError, TokenService

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _mcp(svc: Services) -> McpService:
    if getattr(svc, "_mcp", None) is None:
        svc._mcp = McpService(svc)
    return svc._mcp


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    days: int = Field(default=30, ge=1, le=365)
    tools: list[str] | None = None
    models: list[str] | None = None


@router.get("/tokens")
def tokens(everyone: bool = False, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    return TokenService(svc).list(ident, everyone)


@router.post("/tokens")
def create_token(body: TokenIn, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    known = {t["name"] for t in _mcp(svc).catalog()}
    if body.tools and not set(body.tools) <= known:
        raise HTTPException(422, f"unknown tools: {sorted(set(body.tools) - known)}")
    try:
        return TokenService(svc).create(ident, body.name, body.days, body.tools, body.models)
    except TokenError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/tokens/{tid}/revoke")
def revoke(tid: str, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    try:
        return TokenService(svc).revoke(ident, tid)
    except TokenError as exc:
        raise HTTPException(404, str(exc)) from None


@router.get("/tools")
def tools(_: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    allowed = {t["name"] for t in _mcp(svc).tools_for(None)}
    return {"tools": [t | {"enabled": t["name"] in allowed} for t in _mcp(svc).catalog()],
            "policy": {k: svc.config.policy(f"policy.mcp.{k}") for k in ("enabled", "allow_query", "rate_per_minute", "token_max_days")}}


class TryIn(BaseModel):
    tool: str
    arguments: dict = Field(default_factory=dict)


@router.post("/try")
def try_tool(body: TryIn, ident: Identity = Depends(require(Role.CONSUMER, Role.MODELER, Role.REVIEWER)),
             svc: Services = Depends(services)) -> dict:
    """The tester: the same governed dispatcher agents use, as the signed-in person."""
    try:
        out = _mcp(svc).call(ident, body.tool, dict(body.arguments), channel="tester")
    except ToolDenied as exc:
        return {"ok": False, "result": {"error": "denied", "message": str(exc)}}
    except TypeError as exc:
        return {"ok": False, "result": {"error": "bad_arguments", "message": str(exc)}}
    return out


@router.get("/endpoint")
def endpoint(request: Request, _: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    base = str(request.base_url).rstrip("/")
    proto = request.headers.get("X-Forwarded-Proto")
    host = request.headers.get("X-Forwarded-Host")
    if proto and host:
        base = f"{proto}://{host}"
    return {"url": f"{base}/mcp", "transport": "streamable-http", "auth": "Authorization: Bearer <agent token>",
            "alt_header": "X-SF-Token", "enabled": bool(svc.config.policy("policy.mcp.enabled")),
            "auth_mode": svc.app.auth_mode.value, "mode": svc.app.mode.value}


@router.get("/activity")
def activity(limit: int = 200, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> list[dict]:
    """Agent calls: your own, or everyone's for reviewers and admins."""
    actor = None if ident.has(Role.REVIEWER) else ident.username
    return svc.audit.recent(limit, action_prefix="mcp.", actor=actor)
