from __future__ import annotations

import platform
from importlib import metadata

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from semantic_forge import __version__
from semantic_forge.api.deps import identity, require, root_services, services
from semantic_forge.security.identity import ROLE_LABELS, Identity, Role
from semantic_forge.services import workspaces
from semantic_forge.services.container import Services

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict:
    """Liveness: the process is up. No authentication, no details."""
    return {"status": "ok", "version": __version__}


@router.get("/ready")
def ready(response: Response, svc: Services = Depends(root_services)) -> dict:
    """Readiness: the database is reachable and Helios has a working configuration."""
    checks = {}
    try:
        with svc.db.session() as s:
            s.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001
        checks["database"] = "failed"
    h = svc.helios.health()
    checks["helios"] = h.get("status", "unknown")
    problems = svc.app.problems()
    ok = checks["database"] == "ok" and checks["helios"] in ("healthy", "degraded") and not problems
    if not ok:
        response.status_code = 503
    return {"status": "ready" if ok else "not_ready", "checks": checks, "problems": problems}


@router.get("/me")
def me(ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return {"username": ident.username, "roles": sorted(r.value for r in ident.roles),
            "role_labels": {r.value: ROLE_LABELS[r] for r in ident.roles}, "auth_method": ident.method,
            "mode": svc.app.mode.value, "workspace": svc.workspace,
            "first_admin": (svc.roles.first_admin() or {}).get("username") == ident.username}


# ---------------------------------------------------------------------------- workspaces
class WorkspaceIn(BaseModel):
    name: str


class ResetIn(BaseModel):
    packs: list[str] | None = None


@router.get("/workspace")
def workspace(ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    return workspaces.describe(svc, ident, svc.workspace)


@router.post("/workspace")
def switch_workspace(body: WorkspaceIn, request: Request, response: Response, ident: Identity = Depends(identity),
                     root: Services = Depends(root_services)) -> dict:
    """Remember the chosen workspace in a cookie. Switching is instant: nothing restarts."""
    name = body.name.strip().lower()
    if name not in workspaces.NAMES:
        raise HTTPException(422, "unknown workspace; use live or demo")
    if not workspaces.can_open(root, ident, name):
        root.audit.record(ident.username, "workspace.switch", target=name, outcome="denied",
                          details={"policy": workspaces.demo_policy(root)})
        raise HTTPException(403, "the Demo workspace is not available to you; an administrator can grant the Demo presenter role")
    secure = request.url.scheme == "https" or request.headers.get("X-Forwarded-Proto") == "https"
    response.set_cookie(workspaces.COOKIE, name, httponly=True, samesite="strict", secure=secure, max_age=180 * 86400, path="/")
    root.audit.for_workspace(name).record(ident.username, "workspace.switch", target=name)
    return workspaces.describe(root, ident, name)


@router.post("/workspace/demo/reset")
def reset_demo(body: ResetIn, ident: Identity = Depends(require(Role.ADMIN)), root: Services = Depends(root_services)) -> dict:
    return workspaces.reset_demo(root, ident.username, body.packs)


@router.post("/workspace/demo/remove")
def remove_demo(ident: Identity = Depends(require(Role.ADMIN)), root: Services = Depends(root_services)) -> dict:
    return workspaces.remove_demo(root, ident.username)


@router.get("/setup/status")
def setup_status(ident: Identity = Depends(identity), svc: Services = Depends(services)) -> dict:
    """What the first-launch wizard needs: what is configured, from where, and what is missing."""
    view = svc.config.view()
    fields = {f["key"]: f for f in view["fields"]}

    def configured(key: str) -> bool:
        f = fields[key]
        return bool(f.get("set") or f.get("value"))

    from semantic_forge.demo import packs
    installed = svc.config.ui_values().get(packs.INSTALLED_KEY) or []
    llm = configured("llm.provider")
    warehouse = configured("connections.default.host")
    steps = [
        {"id": "deployment", "label": "Deployment checks", "done": not svc.app.problems(), "detail": svc.app.problems()},
        {"id": "llm", "label": "Connect the AI inference endpoint", "done": llm,
         "detail": "from the environment" if fields["llm.provider"]["locked"] else None},
        {"id": "warehouse", "label": "Connect Impala", "done": warehouse,
         "detail": "from the environment" if fields["connections.default.host"]["locked"] else None},
        {"id": "atlas", "label": "Connect Atlas (optional)", "done": configured("catalogs.default.base_url"), "optional": True},
        {"id": "demo", "label": "Or load a demo pack", "done": bool(installed), "optional": True},
    ]
    return {"mode": svc.app.mode.value, "needs_setup": not (warehouse or installed), "steps": steps,
            "workbench_detected": bool(__import__("os").environ.get("CDSW_PROJECT_ID")),
            "profile": view["profile"], "secrets_available": view["secrets_available"],
            "helios_error": svc.helios.last_error, "can_configure": ident.has()}


@router.get("/about")
def about() -> dict:
    def v(name: str) -> str | None:
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            return None
    return {"semantic_forge": __version__, "python": platform.python_version(),
            "helios": {p: v(p) for p in ("helios-semantic", "helios-cortex", "helios-model", "helios-serve", "helios-mcp", "helios-cloudera")},
            "ossie_spec": _ossie_version()}


def _ossie_version() -> str | None:
    try:
        from helios_cortex.ossie.format import SPEC_VERSION
        return SPEC_VERSION
    except Exception:  # noqa: BLE001
        return None
