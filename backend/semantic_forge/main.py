"""The Semantic Forge application: one process, one port, serving the API and the UI."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from semantic_forge import __version__
from semantic_forge.app_settings import AppSettings, get_app_settings
from semantic_forge.logging_setup import configure_logging
from semantic_forge.services.container import Services

log = logging.getLogger("semantic_forge")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "SAMEORIGIN",
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'self'"),
}


def create_app(settings: AppSettings | None = None) -> FastAPI:
    settings = settings or get_app_settings()
    configure_logging(settings.log_level)
    problems = settings.problems()
    if problems:
        # Fail closed: an enterprise deployment that cannot verify identity or protect secrets does not start.
        raise SystemExit("Semantic Forge refused to start:\n  - " + "\n  - ".join(problems))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.services = Services.build(settings)
        log.info("Semantic Forge %s started in %s mode (auth: %s)", __version__, settings.mode.value, settings.auth_mode.value)
        yield
        app.state.services.jobs.shutdown()

    app = FastAPI(title="Semantic Forge — AI Data Product Studio", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        t0 = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error rid=%s path=%s", rid, request.url.path)
            response = JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
        response.headers["X-Request-ID"] = rid
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            ws = getattr(request.state, "workspace", None)
            if ws is not None:                              # which workspace answered, so the UI never shows a mix
                response.headers["X-SF-Workspace"] = ws.workspace
                if getattr(request.state, "workspace_denied", False):
                    response.headers["X-SF-Workspace-Denied"] = "1"
            log.info("rid=%s %s %s %s %.0fms", rid, request.method, request.url.path, response.status_code,
                     (time.monotonic() - t0) * 1000)
        return response

    from semantic_forge.api import admin, agents, ask, catalog, discovery, governance, knowledge, mcp, sources, system
    app.include_router(system.router)
    app.include_router(discovery.router)
    app.include_router(catalog.router)
    app.include_router(ask.router)
    app.include_router(agents.router)
    app.include_router(knowledge.router)
    app.include_router(governance.router)
    app.include_router(mcp.router)
    app.include_router(admin.router)
    app.include_router(sources.router)

    static = settings.static_dir or Path(__file__).parent / "static"
    if (static / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "not found"}, status_code=404)
            candidate = (static / path).resolve()
            if path and candidate.is_file() and static.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(static / "index.html")
    return app
