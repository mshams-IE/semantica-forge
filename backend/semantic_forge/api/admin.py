from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from semantic_forge.api.deps import require, services
from semantic_forge.security.identity import Identity, Role
from semantic_forge.services import connectivity
from semantic_forge.services.config_service import SPECS, ConfigError
from semantic_forge.services.container import Services

router = APIRouter(prefix="/api/admin", tags=["admin"])
admin = require(Role.ADMIN)


class ConfigUpdate(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str | None] = Field(default_factory=dict)   # None or "" clears a secret


@router.get("/config")
def get_config(_: Identity = Depends(admin), svc: Services = Depends(services)) -> dict:
    view = svc.config.view()
    view["runtime"] = {"error": svc.helios.last_error}
    return view


@router.put("/config")
def put_config(body: ConfigUpdate, ident: Identity = Depends(admin), svc: Services = Depends(services)) -> dict:
    try:
        changed = svc.config.save(body.values, body.secrets, ident.username)
    except ConfigError as exc:
        svc.audit.record(ident.username, "config.update", outcome="error", details={"keys": sorted([*body.values, *body.secrets]), "error": str(exc)})
        raise HTTPException(422, str(exc)) from None
    restart = sorted(k for k in changed if SPECS.get(k) and SPECS[k].restart)
    svc.audit.record(ident.username, "config.update", details={
        "changed": sorted(changed), "secrets_changed": sorted(k for k in body.secrets if k in changed), "restart_required": restart})
    if changed:
        svc.reload_all()
    view = svc.config.view()
    view["runtime"] = {"error": svc.helios.last_error}
    view["changed"], view["restart_required"] = changed, restart
    return view


@router.post("/config/test/{section}")
def test_config(section: str, body: ConfigUpdate | None = None, ident: Identity = Depends(admin),
                svc: Services = Depends(services)) -> dict:
    """Test a section with the saved values, or with unsaved values from the form."""
    body = body or ConfigUpdate()
    try:
        clean = svc.config.validate_values(body.values) if body.values else {}
        eff = svc.config.build(overrides={**svc.config.ui_values(), **clean},
                               secret_overrides={k: v for k, v in body.secrets.items() if v})
    except ConfigError as exc:
        return {"status": "failed", "checks": [{"id": "config", "label": "Configuration valid", "status": "failed",
                                                 "detail": str(exc), "hint": "Fix the values above.", "ms": None, "data": {}}]}
    s = eff.settings
    if section == "llm":
        checks = connectivity.test_llm(s)
    elif section == "impala":
        checks = connectivity.test_engine(s, "default", svc.helios.caller(ident))
    elif section == "atlas":
        checks = connectivity.test_atlas(s)
    elif section == "storage":
        h = svc.helios.health()
        checks = [connectivity.Check(c["id"], c["label"], "ok" if c["status"] == "healthy" else "warning" if c["status"] == "degraded" else "failed",
                                     c.get("description", "")) for c in h.get("components", [])]
    else:
        raise HTTPException(404, f"no test for section {section!r}")
    result = connectivity.summarize(checks)
    svc.audit.record(ident.username, f"config.test.{section}", outcome="ok" if result["status"] != "failed" else "error",
                     details={"status": result["status"]})
    return result


@router.get("/roles")
def roles(_: Identity = Depends(admin), svc: Services = Depends(services)) -> list[dict]:
    return svc.roles.assignments()


class Grant(BaseModel):
    username: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._@\-\\]+$")
    role: Role


@router.post("/roles")
def grant(body: Grant, ident: Identity = Depends(admin), svc: Services = Depends(services)) -> list[dict]:
    svc.roles.grant(body.username, body.role, ident.username)
    svc.audit.record(ident.username, "roles.grant", target=body.username, details={"role": body.role.value})
    return svc.roles.assignments()


@router.delete("/roles/{username}/{role}")
def revoke(username: str, role: Role, ident: Identity = Depends(admin), svc: Services = Depends(services)) -> list[dict]:
    svc.roles.revoke(username, role)
    svc.audit.record(ident.username, "roles.revoke", target=username, details={"role": role.value})
    return svc.roles.assignments()


@router.get("/audit")
def audit(limit: int = 200, action: str | None = None, actor: str | None = None, workspace: str | None = None,
          _: Identity = Depends(admin), svc: Services = Depends(services)) -> list[dict]:
    """The whole installation's trail; each event names its workspace. Filter with ?workspace=live|demo."""
    return svc.audit.recent(limit, action, actor, workspace=workspace or None)


@router.get("/diagnostics")
def diagnostics(_: Identity = Depends(admin), svc: Services = Depends(services)) -> dict:
    from semantic_forge.api.system import about
    from semantic_forge.migrations import current
    return {"about": about(), "mode": svc.app.mode.value, "auth_mode": svc.app.auth_mode.value,
            "deployment_problems": svc.app.problems(), "helios": svc.helios.health(), "helios_error": svc.helios.last_error,
            "app_db_revision": current(svc.app.db_url), "data_dir": str(svc.app.data_dir.resolve()),
            "secret_key_source": svc.secrets.key_source}
