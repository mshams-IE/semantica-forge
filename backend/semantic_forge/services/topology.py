"""The connection map: every external system Semantic Forge depends on, with its configured
state and the outcome of its most recent connection test. Cheap to compute: no network
calls are made here (tests run only when someone presses Test)."""
from __future__ import annotations

from datetime import UTC, datetime

from typing import Any
from urllib.parse import urlparse


def _host(value: str | None) -> str | None:
    if not value:
        return None
    if "://" in value:
        u = urlparse(value.replace("jdbc:", ""))
        return u.hostname
    return value.split(":")[0].split("/")[0]


def _last_test(svc, section: str) -> dict | None:  # noqa: ANN001
    for e in svc.audit.recent(300, f"config.test.{section}"):
        return {"status": e["details"].get("status", "ok" if e["outcome"] == "ok" else "failed"), "at": e["at"], "by": e["actor"]}
    return None


def topology(svc) -> dict[str, Any]:  # noqa: ANN001
    s = svc.helios.settings
    nodes: list[dict[str, Any]] = []
    for name, c in s.connections.items():
        demo = name in svc.helios.demo_connections
        opts = c.options or {}
        last = None if demo else _last_test(svc, "impala" if name == "default" else name)
        label = {"impala": "Impala", "duckdb": "DuckDB", "trino": "Trino"}.get(c.engine, c.engine)
        nodes.append({"id": f"conn:{name}", "kind": "engine", "label": f"{label} demo" if demo else label,
                      "name": name, "engine": c.engine, "identity": c.identity.value, "demo": demo, "configured": True,
                      "host": _host(str(opts.get("host") or "")) or ("local file" if c.engine == "duckdb" else None),
                      "status": "ok" if demo else (last or {}).get("status", "untested"), "last_test": last,
                      "test": None if demo else "impala", "role": "SQL execution, as the signed-in user" if c.identity.value != "service" else "SQL execution (service identity)"})
    in_demo = svc.workspace == "demo"
    live_only = "Live workspace only: Demo runs on the synthetic DuckDB packs"
    if "default" not in s.connections:
        nodes.insert(0, {"id": "conn:default", "kind": "engine", "label": "Impala", "name": "default", "engine": "impala", "identity": None,
                         "demo": False, "configured": False, "host": None, "status": "live_only" if in_demo else "off", "last_test": None, "test": None if in_demo else "impala",
                         "role": live_only if in_demo else "Enterprise SQL over Iceberg: not configured yet"})
    cat = s.catalog()
    nodes.append({"id": "catalog", "kind": "catalog", "label": "Apache Atlas", "configured": bool(cat and cat.catalog == "atlas"),
                  "host": _host(str((cat.options or {}).get("base_url") or "")) if cat else None,
                  "status": "live_only" if in_demo else ((_last_test(svc, "atlas") or {}).get("status", "untested") if cat else "off"),
                  "last_test": _last_test(svc, "atlas"), "test": None if in_demo else "atlas", "role": live_only if in_demo else "Glossary, metadata and lineage (optional)"})
    llm = s.llm
    nodes.append({"id": "llm", "kind": "llm", "label": "AI inference", "configured": bool(llm.provider),
                  "host": _host(llm.base_url), "model": llm.model if llm.provider else None,
                  "status": (_last_test(svc, "llm") or {}).get("status", "untested") if llm.provider else "off", "last_test": _last_test(svc, "llm"),
                  "test": "llm", "role": "Semantic proposals and explanations"})
    h = svc.helios.health()
    nodes.append({"id": "registry", "kind": "registry", "label": "Model registry", "configured": True,
                  "host": "PostgreSQL" if s.registry_url and s.registry_url.get_secret_value().startswith("postgres") else "embedded SQLite",
                  "status": {"healthy": "ok", "degraded": "warning"}.get(h.get("status"), "failed"), "last_test": None,
                  "test": "storage", "role": f"{h.get('model_count', 0)} published model(s), Ossie artifacts", "models": h.get("model_count", 0)})
    nodes.append(_mcp_node(svc))
    queries = svc.audit.counts("helios.run_query")
    return {"hub": {"label": "Semantic Forge", "helios": svc.helios.health().get("version"), "mode": svc.app.mode.value},
            "nodes": nodes, "activity": {"queries": queries, "denied": svc.audit.counts("helios.run_query", "denied")}}


def _mcp_node(svc) -> dict:  # noqa: ANN001
    """The agent endpoint as it is configured now: enabled by policy, live tokens, recent calls."""
    from sqlalchemy import func, select

    from semantic_forge.db import ApiToken
    enabled = bool(svc.config.policy("policy.mcp.enabled"))
    now = datetime.now(UTC)
    with svc.db.session() as s:
        live = int(s.scalar(select(func.count(ApiToken.id)).where(ApiToken.revoked_at.is_(None), ApiToken.expires_at > now)) or 0)
    calls, denied = svc.audit.counts("mcp.call."), svc.audit.counts("mcp.call.", "denied") + svc.audit.counts("mcp.auth", "denied")
    status = "off" if not enabled else ("ok" if live else "untested")
    role = (f"/mcp with per-agent tokens · {live} live token{'' if live == 1 else 's'} · {calls} call{'' if calls == 1 else 's'}"
            + (f" · {denied} denied" if denied else "")) if enabled else "Disabled by policy (Admin → Governance policies)"
    return {"id": "mcp", "kind": "agents", "label": "Agents (MCP)", "configured": enabled, "host": "/mcp" if enabled else None,
            "status": status, "last_test": None, "test": None, "role": role, "tokens": live, "calls": calls}
