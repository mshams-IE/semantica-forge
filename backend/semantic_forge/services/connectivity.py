"""Connection tests with actionable diagnostics. Each test runs against the effective
(or proposed, unsaved) Helios settings, under a time limit, and never returns a secret."""
from __future__ import annotations

import concurrent.futures
import logging
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from semantic_forge.security.redaction import scrub_text

log = logging.getLogger(__name__)
_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="sf-conntest")


@dataclass
class Check:
    id: str
    label: str
    status: str = "skipped"        # ok | warning | failed | skipped
    detail: str = ""
    hint: str = ""
    ms: float | None = None
    data: dict[str, Any] = field(default_factory=dict)


def _run(check: Check, fn: Callable[[], Any], timeout: float, secrets: set[str]) -> Any:
    t0 = time.monotonic()
    try:
        result = _POOL.submit(fn).result(timeout=timeout)
        check.status = "ok" if check.status == "skipped" else check.status
        return result
    except concurrent.futures.TimeoutError:
        check.status, check.detail = "failed", f"no answer within {timeout:.0f}s"
        check.hint = "Check the host, port and network path (firewall, proxy) from the Workbench session."
    except Exception as exc:  # noqa: BLE001
        check.status = "failed"
        check.detail = scrub_text(f"{type(exc).__name__}: {exc}", secrets)[:600]
        check.hint = diagnose(exc)
    finally:
        check.ms = round((time.monotonic() - t0) * 1000, 1)
    return None


def diagnose(exc: BaseException) -> str:
    text = f"{type(exc).__name__} {exc}".lower()
    if isinstance(exc, ssl.SSLError) or "certificate" in text or "ssl" in text:
        return "TLS verification failed: add your enterprise CA bundle under TLS and trust, then restart the application."
    if "401" in text or "unauthorized" in text or "authentication" in text:
        return "The credentials were refused. Check the user, password or token."
    if "403" in text or "forbidden" in text or "permission" in text or "authoriz" in text:
        return "Signed in, but not allowed. Check Ranger policies or the endpoint's access list for this user."
    if "404" in text or "not found" in text:
        return "The URL or model name does not exist on the server. Check the path and model name."
    if "name or service not known" in text or "nodename" in text or "getaddrinfo" in text:
        return "The host name does not resolve from this session."
    if "connection refused" in text or "connecterror" in text or "timed out" in text:
        return "The service did not accept the connection. Check host, port and network policies."
    if "delegat" in text or "doas" in text or "impersonat" in text or "effective_user" in text:
        return "Impersonation failed: the workload user needs Impala proxy (delegation) rights for this user."
    return "See the detail above; the application log has the full error."


def _secrets_of(settings: Any) -> set[str]:
    out: set[str] = set()
    llm = getattr(settings, "llm", None)
    if llm and llm.api_key:
        out.add(llm.api_key.get_secret_value())
    for conn in getattr(settings, "connections", {}).values():
        pw = (conn.options or {}).get("password") if hasattr(conn, "options") else None
        if pw:
            out.add(pw.get_secret_value() if hasattr(pw, "get_secret_value") else str(pw))
    for cat in getattr(settings, "catalogs", {}).values():
        pw = (cat.options or {}).get("password") if hasattr(cat, "options") else None
        if pw:
            out.add(pw.get_secret_value() if hasattr(pw, "get_secret_value") else str(pw))
    return out


def test_llm(settings: Any, *, sample: bool = True) -> list[Check]:
    from helios_cortex.llm.client import llm_from_settings
    secrets = _secrets_of(settings)
    cfg = settings.llm
    configured = Check("configured", "LLM configured")
    if not cfg.provider:
        configured.status, configured.detail = "failed", "No provider is set."
        configured.hint = "Choose a provider (openai for Cloudera AI Inference) and an endpoint."
        return [configured]
    configured.status, configured.detail = "ok", f"{cfg.provider} · {cfg.model or 'default model'}"
    checks = [configured]
    if cfg.base_url and cfg.provider == "openai":
        models = Check("models", "Endpoint reachable")
        headers = {"Authorization": f"Bearer {cfg.api_key.get_secret_value()}"} if cfg.api_key else {}

        def list_models() -> list[str]:
            r = httpx.get(cfg.base_url.rstrip("/") + "/models", headers=headers, timeout=min(cfg.timeout_seconds, 20))
            r.raise_for_status()
            return [m.get("id") for m in r.json().get("data", []) if isinstance(m, dict)]

        ids = _run(models, list_models, 25, secrets)
        if models.status == "ok":
            models.detail = f"{len(ids or [])} model(s) offered"
            models.data["models"] = (ids or [])[:50]
            if ids and cfg.model and cfg.model not in ids:
                models.status, models.hint = "warning", f"The endpoint does not list {cfg.model!r}; check the model name."
        checks.append(models)
    if sample:
        infer = Check("inference", "Sample inference")
        client = llm_from_settings(cfg)

        def call() -> str:
            return client.complete("You are a connectivity check. Answer with exactly the word: ready",
                                   "Reply with the single word ready.")

        reply = _run(infer, call, cfg.timeout_seconds + 5, secrets)
        if infer.status == "ok":
            infer.detail = f"Model answered: {str(reply).strip()[:60]!r}"
        checks.append(infer)
    return checks


def test_engine(settings: Any, connection: str | None, caller: Any = None) -> list[Check]:
    from helios_cortex.engines import engine_for
    secrets = _secrets_of(settings)
    entry = settings.connection(connection)
    cfg = Check("configured", "Connection configured")
    if entry is None:
        cfg.status, cfg.detail, cfg.hint = "failed", "No connection is configured.", "Set the Impala host and credentials."
        return [cfg]
    cfg.status, cfg.detail = "ok", f"{entry.engine} · identity {entry.identity.value}"
    checks = [cfg]
    try:
        engine = engine_for(entry)
    except Exception as exc:  # noqa: BLE001
        cfg.status, cfg.detail, cfg.hint = "failed", scrub_text(str(exc), secrets)[:400], "Fix the connection options."
        return checks
    ping = Check("ping", "Service identity can connect")
    _run(ping, engine.ping, 30, secrets)
    checks.append(ping)
    if ping.status != "ok":
        return checks
    dbs = Check("databases", "Databases visible")
    names = _run(dbs, lambda: engine.databases(), 30, secrets)
    if dbs.status == "ok":
        dbs.detail = f"{len(names or [])} database(s)"
        dbs.data["databases"] = (names or [])[:200]
    checks.append(dbs)
    ident = Check("caller", "Queries run as the signed-in user")
    if entry.identity.value == "service":
        ident.status = "warning" if entry.engine == "duckdb" else "failed"
        ident.detail = "This connection runs every query as its own service identity."
        ident.hint = ("DuckDB has no users: fine for demo data only." if entry.engine == "duckdb" else
                      "Set Caller identity to impersonate (or token) so Ranger enforces each user's access.")
    elif caller is None:
        ident.detail = "Sign in as a user to test delegation."
    else:
        sql = "SELECT effective_user() AS effective_user" if entry.engine == "impala" else "SELECT current_user AS effective_user"
        res = _run(ident, lambda: engine.query(sql, caller, limit=1), 30, secrets)
        if ident.status == "ok" and res is not None:
            got = (res.dicts() or [{}])[0].get("effective_user")
            ident.data["effective_user"] = got
            if got and str(got).split("@")[0] != caller.username.split("@")[0]:
                ident.status, ident.detail = "failed", f"Query ran as {got!r}, not {caller.username!r}."
                ident.hint = "Impersonation is not in effect; enterprise mode refuses user queries until it is."
            else:
                ident.detail = f"Verified: effective user is {got!r}."
    checks.append(ident)
    return checks


def test_atlas(settings: Any) -> list[Check]:
    secrets = _secrets_of(settings)
    cat = settings.catalog()
    cfg = Check("configured", "Atlas configured")
    if cat is None or cat.catalog != "atlas":
        cfg.status, cfg.detail = "skipped", "No Atlas catalog configured (optional)."
        return [cfg]
    cfg.status, cfg.detail = "ok", "atlas"
    from helios_cloudera.atlas import AtlasClient
    try:
        client = AtlasClient.from_catalog(cat)
    except Exception as exc:  # noqa: BLE001
        cfg.status, cfg.detail = "failed", scrub_text(str(exc), secrets)[:400]
        return [cfg]
    ping = Check("ping", "Atlas reachable and signed in")
    _run(ping, client.ping, 30, secrets)
    gl = Check("glossary", "Business glossaries")
    if ping.status == "ok":
        found = _run(gl, client.list_glossaries, 30, secrets)
        if gl.status == "ok":
            gl.detail = f"{len(found or [])} glossary(ies)"
            gl.data["glossaries"] = [g.get("name") for g in (found or [])][:50]
    return [cfg, ping, gl]


def summarize(checks: list[Check]) -> dict[str, Any]:
    worst = "ok"
    for c in checks:
        if c.status == "failed":
            worst = "failed"
        elif c.status == "warning" and worst != "failed":
            worst = "warning"
    return {"status": worst, "checks": [c.__dict__ for c in checks]}
