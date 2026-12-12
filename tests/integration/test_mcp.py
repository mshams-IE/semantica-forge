"""Authenticated remote MCP: tokens, protocol, identity, restrictions, policy, audit, SDK interop."""
from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time

import pytest
from cryptography.fernet import Fernet

from tests.conftest import make_client
from tests.integration.test_demo_and_helios import wait_job


def rpc(c, method, params=None, token=None, id_=1, headers=None):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    h |= headers or {}
    return c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})


@pytest.fixture
def demo(client):
    j = client.post("/api/demo/packs/refinery/install").json()["job"]
    assert wait_job(client, j)["status"] == "succeeded"
    return client


def new_token(c, **body):
    r = c.post("/api/agents/tokens", json={"name": "agent", "days": 7} | body)
    assert r.status_code == 200, r.text
    return r.json()


def test_endpoint_requires_authentication(demo):
    r = rpc(demo, "tools/list")
    assert r.status_code == 401 and "WWW-Authenticate" in r.headers
    assert rpc(demo, "tools/list", token="sfpat_nope_nope").status_code == 401
    assert rpc(demo, "tools/list", token="not-a-token").status_code == 401
    assert demo.get("/mcp").status_code == 405


def test_token_secret_is_shown_once_and_stored_hashed(demo, tmp_path):
    t = new_token(demo)
    assert t["token"].startswith("sfpat_") and t["state"] == "active"
    listed = demo.get("/api/agents/tokens").json()
    assert all("token" not in x and "secret" not in str(x).lower() for x in listed)
    import sqlite3
    db = sqlite3.connect(tmp_path / "data" / "workspaces" / "demo" / "app.db")    # tokens live in their workspace
    stored = db.execute("select secret_hash from api_tokens").fetchone()[0]
    assert t["token"].split("_", 2)[2] not in stored and len(stored) == 64


def test_protocol_flow_and_governed_tools(demo):
    tok = new_token(demo)["token"]
    init = rpc(demo, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}, tok)
    assert init.status_code == 200 and init.headers.get("Mcp-Session-Id")
    assert init.json()["result"]["protocolVersion"] == "2025-06-18"
    assert demo.post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    names = {t["name"] for t in rpc(demo, "tools/list", token=tok).json()["result"]["tools"]}
    assert {"list_models", "run_query", "ask_question", "list_data_products", "describe_data_product"} <= names
    r = rpc(demo, "tools/call", {"name": "ask_question", "arguments": {"question": "overdue work order count by production unit name"}}, tok).json()["result"]
    assert not r["isError"] and r["structuredContent"]["status"] == "answered"
    assert r["structuredContent"]["evidence"]["identity"]["user"] == "demo-admin"   # the token owner, not a supplied name
    q = rpc(demo, "tools/call", {"name": "run_query", "arguments": {"metrics": ["open_work_order_count"], "limit": 999999}}, tok).json()["result"]
    assert not q["isError"]
    assert rpc(demo, "tools/call", {"name": "nope", "arguments": {}}, tok).json()["error"]["code"] == -32602
    assert rpc(demo, "bogus", token=tok).json()["error"]["code"] == -32601
    traces = demo.get("/api/traces").json()
    assert any(t["channel"] == "mcp" for t in traces)
    acts = demo.get("/api/agents/activity").json()
    assert any(a["action"] == "mcp.call.ask_question" and a["outcome"] == "ok" for a in acts)


def test_agent_cannot_choose_its_identity(demo):
    tok = new_token(demo)["token"]
    r = rpc(demo, "tools/call", {"name": "ask_question", "arguments": {"question": "open work order count", "user": "ceo", "caller": "ceo"}}, tok).json()
    # extra identity arguments are rejected as bad arguments, never honoured
    assert r["result"]["isError"]


def test_token_restrictions_and_revocation(demo):
    t = new_token(demo, tools=["list_models", "describe_model"], models=["refinery"])
    tok = t["token"]
    names = {x["name"] for x in rpc(demo, "tools/list", token=tok).json()["result"]["tools"]}
    assert names == {"list_models", "describe_model"}
    denied = rpc(demo, "tools/call", {"name": "run_query", "arguments": {"metrics": ["open_work_order_count"]}}, tok).json()["result"]
    assert denied["isError"] and denied["structuredContent"]["error"] == "denied"
    other = rpc(demo, "tools/call", {"name": "describe_model", "arguments": {"model": "telecom"}}, tok).json()["result"]
    assert other["isError"] and "not allowed" in other["structuredContent"]["message"]
    assert demo.post(f"/api/agents/tokens/{t['id']}/revoke").json()["state"] == "revoked"
    assert rpc(demo, "tools/list", token=tok).status_code == 401
    assert any(a["outcome"] == "denied" for a in demo.get("/api/agents/activity").json())


def test_policy_limits_lifetime_and_query_tools(demo):
    assert demo.post("/api/agents/tokens", json={"name": "x", "days": 365}).status_code == 422
    demo.put("/api/admin/config", json={"values": {"policy.mcp.allow_query": False}, "secrets": {}})
    tok = new_token(demo)["token"]
    names = {x["name"] for x in rpc(demo, "tools/list", token=tok).json()["result"]["tools"]}
    assert "run_query" not in names and "ask_question" not in names and "list_models" in names


def test_rate_limit(demo):
    demo.put("/api/admin/config", json={"values": {"policy.mcp.rate_per_minute": 3}, "secrets": {}})
    tok = new_token(demo)["token"]
    codes = [rpc(demo, "ping", token=tok).status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and codes[3] == 429


def test_cross_origin_browser_calls_are_refused(demo):
    tok = new_token(demo)["token"]
    assert rpc(demo, "ping", token=tok, headers={"Origin": "https://evil.example"}).status_code == 403


def test_enterprise_proxy_user_must_own_the_token(tmp_path):
    env = dict(SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User", SF_ADMIN_USERS="ops",
               SF_SECRET_KEY=Fernet.generate_key().decode())
    with make_client(tmp_path, **env) as c:
        c.post("/api/admin/roles", headers={"Remote-User": "ops"}, json={"username": "alice", "role": "consumer"})
        tok = c.post("/api/agents/tokens", headers={"Remote-User": "alice"}, json={"name": "a", "days": 7}).json()["token"]
        assert rpc(c, "ping", token=tok).status_code == 200                       # agent outside the proxy: token alone
        assert rpc(c, "ping", token=tok, headers={"Remote-User": "alice"}).status_code == 200
        assert rpc(c, "ping", token=tok, headers={"Remote-User": "mallory"}).status_code == 401
        tid = next(t["id"] for t in c.get("/api/agents/tokens", headers={"Remote-User": "alice"}).json())
        # another person cannot see or revoke alice's token; an admin can
        assert c.get("/api/agents/tokens", headers={"Remote-User": "bob"}).json() == []
        assert c.post(f"/api/agents/tokens/{tid}/revoke", headers={"Remote-User": "bob"}).status_code == 404
        assert any(t["owner"] == "alice" for t in c.get("/api/agents/tokens?everyone=true", headers={"Remote-User": "ops"}).json())
        assert c.post(f"/api/agents/tokens/{tid}/revoke", headers={"Remote-User": "ops"}).json()["state"] == "revoked"
        assert rpc(c, "ping", token=tok).status_code == 401


# ------------------------------------------------------------------ interop with the official MCP SDK client
def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_official_mcp_sdk_client_interop(tmp_path):
    mcp_client = pytest.importorskip("mcp.client.streamable_http")
    from mcp import ClientSession

    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SF_", "HELIOS_"))}
    env.update(SF_DATA_DIR=str(tmp_path / "d"), SF_PORT=str(port), SF_HOST="127.0.0.1")
    subprocess.run([sys.executable, "-m", "semantic_forge.cli", "install-demo", "refinery"], env=env, cwd=tmp_path, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    proc = subprocess.Popen([sys.executable, "-m", "semantic_forge.cli", "serve"], env=env, cwd=tmp_path,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        import httpx
        for _ in range(100):
            try:
                if httpx.get(base + "/api/ready", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        tok = httpx.post(base + "/api/agents/tokens", json={"name": "sdk", "days": 1}).json()["token"]

        async def run():
            http = mcp_client.create_mcp_http_client(headers={"Authorization": f"Bearer {tok}"})
            async with http, mcp_client.streamable_http_client(base + "/mcp", http_client=http) as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    tools = await session.list_tools()
                    res = await session.call_tool("list_models", {})
                    ask = await session.call_tool("ask_question", {"question": "open work order count by equipment type"})
                    return init, tools, res, ask
        init, tools, res, ask = asyncio.run(run())
        assert (getattr(init, "server_info", None) or init.serverInfo).name == "semantic-forge"
        assert "ask_question" in {t.name for t in tools.tools}
        assert not getattr(res, "is_error", getattr(res, "isError", False)) and "refinery" in res.content[0].text
        assert (getattr(ask, "structured_content", None) or ask.structuredContent)["status"] == "answered"
    finally:
        proc.terminate()
        proc.wait(10)
