from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status

from semantic_forge.security.identity import Identity, Role, workbench_permission
from semantic_forge.services.container import Services


def services(request: Request) -> Services:
    return request.app.state.services


def identity(request: Request, svc: Services = Depends(services)) -> Identity:
    cached = getattr(request.state, "identity", None)
    if cached:
        return cached
    username, method, token = svc.auth.username(request)
    if svc.roles.bootstrap_admin(username, workbench_permission(request)):
        svc.audit.record(username, "roles.bootstrap_admin", target=username,
                         details={"reason": "first sign-in, no administrator configured", "method": method,
                                  "workbench_permission": workbench_permission(request)})
    ident = Identity(username, svc.roles.roles_for(username), method, token)
    request.state.identity = ident
    return ident


def require(*roles: Role) -> Callable[..., Identity]:
    def check(request: Request, ident: Identity = Depends(identity), svc: Services = Depends(services)) -> Identity:
        if not ident.has(*roles):
            svc.audit.record(ident.username, "access.denied", target=request.url.path, outcome="denied",
                             details={"needs": [r.value for r in roles]})
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"this needs the {' or '.join(r.value for r in roles)} role")
        return ident
    return check
