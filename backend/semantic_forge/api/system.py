from __future__ import annotations

import platform
from importlib import metadata

from fastapi import APIRouter, Depends, Response

from semantic_forge import __version__
from semantic_forge.api.deps import identity, services
from semantic_forge.security.identity import ROLE_LABELS, Identity
from semantic_forge.services.container import Services

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict:
    """Liveness: the process is up. No authentication, no details."""
    return {"status": "ok", "version": __version__}


@router.get("/ready")
def ready(response: Response, svc: Services = Depends(services)) -> dict:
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
            "mode": svc.app.mode.value,
            "first_admin": (svc.roles.first_admin() or {}).get("username") == ident.username}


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
