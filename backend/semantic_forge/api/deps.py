from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status

from semantic_forge.security.identity import Identity, Role, workbench_permission
from semantic_forge.services import workspaces
from semantic_forge.services.container import Services


def root_services(request: Request) -> Services:
    """The Live view, with the shared core (identity, roles, settings, audit)."""
    return request.app.state.services


def _requested(request: Request) -> str | None:
    name = (request.headers.get(workspaces.HEADER) or request.cookies.get(workspaces.COOKIE) or "").strip().lower()
    return name if name in workspaces.NAMES else None


def identity(request: Request, svc: Services = Depends(root_services)) -> Identity:
    cached = getattr(request.state, "identity", None)
    if cached:
        return cached
    username, method, token = svc.auth.username(request)
    if svc.roles.bootstrap_admin(username, workbench_permission(request)):
        svc.audit.record(username, "roles.bootstrap_admin", target=username,
                         details={"reason": "first sign-in, no administrator configured", "method": method,
                                  "workbench_permission": workbench_permission(request)})
    ident = Identity(username, svc.roles.roles_for(username), method, token)
    # Pick the workspace. Asking for one you may not open falls back to Live (and says so in the header).
    asked = _requested(request)
    name = asked or workspaces.default_for(svc, ident)
    if not workspaces.can_open(svc, ident, name):
        name = "live"
    if name == "demo":
        ident = Identity(ident.username, workspaces.demo_roles(ident), ident.method, ident.token)
    request.state.identity = ident
    request.state.workspace = svc.view(name)
    request.state.workspace_denied = bool(asked and asked != name)
    return ident


def services(request: Request) -> Services:
    """The services of the request's workspace. Anonymous requests (health) see Live."""
    ws = getattr(request.state, "workspace", None)
    if ws is not None:
        return ws
    root = root_services(request)
    try:
        identity(request, root)
    except HTTPException:
        return root
    return request.state.workspace


def require(*roles: Role) -> Callable[..., Identity]:
    def check(request: Request, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> Identity:
        if not ident.has(*roles):
            svc.audit.record(ident.username, "access.denied", target=request.url.path, outcome="denied",
                             details={"needs": [r.value for r in roles]})
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"this needs the {' or '.join(r.value for r in roles)} role")
        return ident
    return check
