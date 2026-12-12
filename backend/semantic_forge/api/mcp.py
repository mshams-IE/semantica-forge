"""Authenticated remote MCP endpoint (JSON-RPC 2.0 over Streamable HTTP, JSON responses).

Not the stdio helios-mcp server exposed to a network: every request must carry an agent token
(``Authorization: Bearer sfpat_…`` or ``X-SF-Token``) or, in JWT mode, a verified JWT. The caller
is the token's owner or the JWT subject — never a name the agent supplies.
"""
from __future__ import annotations

import hmac
import json
import logging
import secrets
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from semantic_forge.app_settings import AuthMode
from semantic_forge.security.identity import Identity
from semantic_forge.services.mcp_server import INSTRUCTIONS, PROTOCOL_VERSIONS, SERVER_INFO, McpService, ToolDenied, content
from semantic_forge.services.tokens import PREFIX, TokenError, TokenService

router = APIRouter(tags=["mcp"])
log = logging.getLogger("semantic_forge.mcp")
_UNAUTH = {"WWW-Authenticate": 'Bearer realm="semantic-forge", error="invalid_token"'}


def _err(id_: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _authenticate(request: Request, svc) -> tuple[Identity, dict | None]:  # noqa: ANN001
    raw = request.headers.get("X-SF-Token", "").strip()
    auth = request.headers.get("Authorization", "")
    if not raw and auth.lower().startswith("bearer "):
        raw = auth[7:].strip()
    if not raw:
        raise PermissionError("an agent token or bearer JWT is required")
    if raw.startswith(PREFIX):
        try:
            ident, token = TokenService(svc).verify(raw)
        except TokenError as exc:
            raise PermissionError(str(exc)) from None
        s = svc.app
        if s.user_header:
            proxied = request.headers.get(s.user_header, "").strip()
            trusted = not s.trusted_proxy_secret or hmac.compare_digest(
                request.headers.get("X-SF-Proxy-Secret", ""), s.trusted_proxy_secret.get_secret_value())
            if proxied and trusted and proxied != ident.username:
                raise PermissionError("the signed-in user does not own this token")
        return ident, token
    if svc.app.auth_mode is AuthMode.JWT:
        from fastapi import HTTPException
        try:
            user = svc.auth.verify_jwt(raw)
        except HTTPException:
            raise PermissionError("invalid or expired token") from None
        return Identity(user, svc.roles.roles_for(user), "jwt", raw), None
    raise PermissionError("unrecognised token")


def _origin_ok(request: Request) -> bool:
    """Reject browser cross-origin calls (DNS-rebinding protection from the MCP transport spec)."""
    origin = request.headers.get("Origin")
    if not origin:
        return True
    host = request.headers.get("X-Forwarded-Host") or request.headers.get("Host", "")
    return urlsplit(origin).netloc == host


@router.post("/mcp")
async def mcp(request: Request) -> Response:
    raw = await request.body()
    return await run_in_threadpool(_handle, request, raw)


def _token_workspace(request: Request, root):  # noqa: ANN001, ANN202
    """Agent tokens belong to the workspace they were created in; that workspace answers the call.
    Bearer JWTs act in Live."""
    from semantic_forge.db import ApiToken
    raw = request.headers.get("X-SF-Token", "").strip() or request.headers.get("Authorization", "")[7:].strip()
    if raw.startswith(PREFIX):
        tid = raw[len(PREFIX):].partition("_")[0]
        demo = root.view("demo")
        with demo.db.session() as s:
            if tid and s.get(ApiToken, tid) is not None:
                return demo
    return root


def _handle(request: Request, raw: bytes) -> Response:  # noqa: C901
    from semantic_forge.services import workspaces
    root = request.app.state.services
    svc = _token_workspace(request, root)
    if not _origin_ok(request):
        return JSONResponse(_err(None, -32600, "cross-origin requests are not allowed"), status_code=403)
    pv = request.headers.get("MCP-Protocol-Version")
    if pv and pv not in PROTOCOL_VERSIONS:
        return JSONResponse(_err(None, -32600, f"unsupported MCP protocol version {pv}"), status_code=400)
    try:
        ident, token = _authenticate(request, svc)
        if svc.workspace == "demo":
            if not workspaces.can_open(root, ident, "demo"):
                raise PermissionError("this token belongs to the Demo workspace, which its owner can no longer open")
            from semantic_forge.security.identity import Identity
            ident = Identity(ident.username, workspaces.demo_roles(ident), ident.method, ident.token)
    except PermissionError as exc:
        svc.audit.record("anonymous", "mcp.auth", outcome="denied", details={"reason": str(exc)})
        return JSONResponse(_err(None, -32001, f"unauthorized: {exc}"), status_code=401, headers=_UNAUTH)
    if token and not _limiter(svc).rate_ok(token["id"]):
        return JSONResponse(_err(None, -32002, "rate limit exceeded for this token"), status_code=429, headers={"Retry-After": "60"})
    try:
        payload = json.loads(raw or b"null")
    except ValueError:
        return JSONResponse(_err(None, -32700, "parse error"), status_code=400)
    server = _server(svc)
    batch = isinstance(payload, list)
    messages = payload if batch else [payload]
    if not messages or not all(isinstance(m, dict) for m in messages):
        return JSONResponse(_err(None, -32600, "invalid request"), status_code=400)
    replies, headers = [], {}
    for m in messages:
        if m.get("jsonrpc") != "2.0" or not isinstance(m.get("method"), str):
            if "id" in m and "method" not in m:
                continue  # a client response to a server request: we send none, ignore
            replies.append(_err(m.get("id"), -32600, "invalid request"))
            continue
        if "id" not in m:
            continue  # notification (e.g. notifications/initialized)
        id_, method, params = m["id"], m["method"], m.get("params") or {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            headers["Mcp-Session-Id"] = secrets.token_hex(16)
            replies.append({"jsonrpc": "2.0", "id": id_, "result": {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}})
            svc.audit.record(ident.username, "mcp.session", target=token["id"] if token else "jwt",
                             details={"client": params.get("clientInfo"), "protocol": asked})
        elif method == "ping":
            replies.append({"jsonrpc": "2.0", "id": id_, "result": {}})
        elif method == "tools/list":
            replies.append({"jsonrpc": "2.0", "id": id_, "result": {"tools": [server.as_mcp(t) for t in server.tools_for(token)]}})
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if not isinstance(name, str) or not isinstance(args, dict):
                replies.append(_err(id_, -32602, "tools/call needs a name and an arguments object"))
                continue
            if name not in {t["name"] for t in server.catalog()}:
                replies.append(_err(id_, -32602, f"unknown tool {name!r}"))
                continue
            try:
                out = server.call(ident, name, dict(args), token=token, channel="mcp")
                replies.append({"jsonrpc": "2.0", "id": id_, "result": content(out["result"], not out["ok"])})
            except ToolDenied as exc:
                replies.append({"jsonrpc": "2.0", "id": id_, "result": content({"error": "denied", "message": str(exc)}, True)})
            except TypeError as exc:
                replies.append({"jsonrpc": "2.0", "id": id_, "result": content({"error": "bad_arguments", "message": str(exc)}, True)})
            except Exception as exc:  # noqa: BLE001 - reported to the agent as a tool error, logged here
                log.exception("tool %s failed", name)
                replies.append({"jsonrpc": "2.0", "id": id_, "result": content({"error": "failed", "message": type(exc).__name__}, True)})
        else:
            replies.append(_err(id_, -32601, f"method not found: {method}"))
    if not replies:
        return Response(status_code=202, headers=headers)
    return JSONResponse(replies if batch else replies[0], headers=headers)


@router.get("/mcp")
@router.delete("/mcp")
def mcp_other() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})


def _server(svc) -> McpService:  # noqa: ANN001
    if getattr(svc, "_mcp", None) is None:
        svc._mcp = McpService(svc)
    return svc._mcp


def _limiter(svc) -> TokenService:  # noqa: ANN001
    if getattr(svc, "_tokens", None) is None:
        svc._tokens = TokenService(svc)
    return svc._tokens
