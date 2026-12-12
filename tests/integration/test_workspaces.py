"""Live and Demo workspaces in one deployment: isolation, access, agents, reset, and the upgrade move."""
from __future__ import annotations

import json

from cryptography.fernet import Fernet

from tests.conftest import make_client

Q = "What was the corrective maintenance cost by equipment type?"
ENTERPRISE = dict(SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User", SF_ADMIN_USERS="ops")
OPS, ALICE, PAT = {"Remote-User": "ops"}, {"Remote-User": "alice"}, {"Remote-User": "pat"}


def _enterprise(tmp_path):
    return make_client(tmp_path, **ENTERPRISE, SF_SECRET_KEY=Fernet.generate_key().decode())


def _wait(c, job, headers=None):
    import time
    for _ in range(400):
        j = c.get(f"/api/jobs/{job}", headers=headers).json()
        if j.get("status") in ("succeeded", "failed", "cancelled"):
            return j
        time.sleep(0.3)
    raise AssertionError(f"job {job} did not finish: {j}")


def _install(c, pack="refinery", headers=None):
    j = c.post(f"/api/demo/packs/{pack}/install", headers=headers).json()["job"]
    assert _wait(c, j, headers)["status"] == "succeeded"


def _in(c, ws, headers=None):
    return {**(headers or {}), "X-SF-Workspace": ws}


def test_demo_content_never_reaches_live(tmp_path):
    with _enterprise(tmp_path) as c:
        assert c.get("/api/workspace", headers=OPS).json()["current"] == "live"          # enterprise lands in Live
        assert c.post("/api/demo/packs/refinery/install", headers=OPS).status_code == 409  # packs install only into Demo
        _install(c, headers=_in(c, "demo", OPS))
        demo, live = _in(c, "demo", OPS), _in(c, "live", OPS)
        assert c.post("/api/ask", headers=demo, json={"question": Q}).json()["status"] == "answered"
        r = c.post("/api/ask", headers=live, json={"question": Q})
        assert r.json()["status"] == "refused" and r.headers["X-SF-Workspace"] == "live"
        assert c.get("/api/products", headers=live).json() == [] and c.get("/api/models", headers=live).json() == []
        assert c.get("/api/sources", headers=live).json()["data_sources"] == []
        assert [d["id"] for d in c.get("/api/sources", headers=demo).json()["data_sources"]] == ["demo_refinery"]
        assert c.get("/api/documents/search", headers=live, params={"q": "bearing"}).json()["results"] == []
        assert c.get("/api/governance/overview", headers=live).json()["suites"] == []
        # one audit trail, every event labelled; admins see both
        trail = c.get("/api/admin/audit", headers=OPS, params={"limit": 500}).json()
        assert {"live", "demo"} <= {e["workspace"] for e in trail}
        assert all(e["workspace"] == "demo" for e in c.get("/api/admin/audit", headers=OPS, params={"workspace": "demo"}).json())


def test_who_may_open_demo_follows_policy_and_presenter_role(tmp_path):
    with _enterprise(tmp_path) as c:
        _install(c, headers=_in(c, "demo", OPS))
        # a consumer asking for Demo is answered from Live, and told so
        r = c.get("/api/products", headers=_in(c, "demo", ALICE))
        assert r.json() == [] and r.headers["X-SF-Workspace"] == "live" and r.headers.get("X-SF-Workspace-Denied") == "1"
        assert c.post("/api/workspace", headers=ALICE, json={"name": "demo"}).status_code == 403
        assert c.get("/api/workspace", headers=ALICE).json()["available"] == ["live"]
        # the presenter role opens Demo, where the whole story can be run; Live roles are unchanged
        c.post("/api/admin/roles", headers=OPS, json={"username": "pat", "role": "presenter"})
        sw = c.post("/api/workspace", headers=PAT, json={"name": "demo"})
        assert sw.status_code == 200 and "sf_workspace=demo" in sw.headers["set-cookie"] and "HttpOnly" in sw.headers["set-cookie"]
        me_demo = c.get("/api/me", headers=_in(c, "demo", PAT)).json()
        me_live = c.get("/api/me", headers=_in(c, "live", PAT)).json()
        assert {"modeler", "reviewer"} <= set(me_demo["roles"]) and "admin" not in me_demo["roles"]
        assert "modeler" not in me_live["roles"] and me_live["workspace"] == "live"
        assert c.post("/api/products", headers=_in(c, "live", PAT), json={"id": "x-1", "model_id": "refinery"}).status_code == 403
        # admins can open Demo to everyone, or close it
        c.put("/api/admin/config", headers=OPS, json={"values": {"policy.workspace.demo_access": "everyone"}, "secrets": {}})
        assert c.get("/api/workspace", headers=ALICE).json()["available"] == ["live", "demo"]
        c.put("/api/admin/config", headers=OPS, json={"values": {"policy.workspace.demo_access": "off"}, "secrets": {}})
        assert c.get("/api/workspace", headers=OPS).json()["available"] == ["live"]
        assert c.get("/api/products", headers=_in(c, "demo", OPS)).headers["X-SF-Workspace"] == "live"


def test_agent_tokens_stay_in_their_workspace(tmp_path):
    with _enterprise(tmp_path) as c:
        _install(c, headers=_in(c, "demo", OPS))
        demo_tok = c.post("/api/agents/tokens", headers=_in(c, "demo", OPS), json={"name": "demo-bot", "days": 7}).json()["token"]
        live_tok = c.post("/api/agents/tokens", headers=_in(c, "live", OPS), json={"name": "live-bot", "days": 7}).json()["token"]
        assert [t["name"] for t in c.get("/api/agents/tokens", headers=_in(c, "live", OPS)).json()] == ["live-bot"]

        def models(tok):
            r = c.post("/mcp", headers={"Authorization": f"Bearer {tok}", "Remote-User": "ops", "Accept": "application/json"},
                       json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_models", "arguments": {}}})
            return r.status_code, [m["name"] for m in (r.json().get("result", {}).get("structuredContent") or {}).get("models", [])]
        assert models(demo_tok) == (200, ["refinery"])
        assert models(live_tok) == (200, [])
        # closing Demo also stops its tokens
        c.put("/api/admin/config", headers=OPS, json={"values": {"policy.workspace.demo_access": "off"}, "secrets": {}})
        assert models(demo_tok)[0] == 401


def test_reset_and_remove_touch_only_demo(tmp_path):
    with _enterprise(tmp_path) as c:
        _install(c, headers=_in(c, "demo", OPS))
        c.post("/api/agents/tokens", headers=_in(c, "live", OPS), json={"name": "live-bot", "days": 7})
        assert c.post("/api/workspace/demo/remove", headers=ALICE).status_code == 403
        assert c.post("/api/workspace/demo/remove", headers=OPS).json() == {"removed": ["refinery"]}
        assert c.get("/api/products", headers=_in(c, "demo", OPS)).json() == []
        assert c.get("/api/workspace", headers=OPS).json()["demo"] == {"packs": [], "models": 0}
        r = c.post("/api/workspace/demo/reset", headers=OPS, json={"packs": ["telecom"]}).json()
        assert _wait(c, r["job"], _in(c, "demo", OPS))["status"] == "succeeded"        # the job lives in Demo
        assert {p["id"] for p in c.get("/api/products", headers=_in(c, "demo", OPS)).json()} == {"network-availability", "customer-impact"}
        assert [t["name"] for t in c.get("/api/agents/tokens", headers=_in(c, "live", OPS)).json()] == ["live-bot"]


def test_upgrade_moves_demo_packs_out_of_live(tmp_path):
    """An installation from before workspaces had its demo packs in Live; the first start moves them."""
    from semantic_forge.db import ConfigEntry
    from semantic_forge.demo import packs
    from semantic_forge.services import workspaces
    with make_client(tmp_path) as c:
        root = c.app.state.services
        packs.install("refinery", demo_dir=root.app.demo_dir, runtime=root.helios, config=root.config, actor="old")  # old layout
        with root.shared_db.session() as s:
            s.delete(s.get(ConfigEntry, workspaces.MIGRATED_KEY))
        from semantic_forge.services.products import ProductService
        from semantic_forge.security.identity import Identity, Role
        ProductService(root).create(Identity("me", frozenset({Role.MODELER, Role.CONSUMER}), "local"),
                                    {"id": "my-own", "name": "Mine", "model_id": "refinery", "datasets": ["sap_aufk"]})
        assert root.helios.stores.models.sources()                                       # the pack is in Live
    with make_client(tmp_path) as c:                                                       # restart on the new release
        live, demo = _in(c, "live"), _in(c, "demo")
        assert c.get("/api/models", headers=live).json() == [] and c.get("/api/products", headers=live).json() == []
        assert c.get("/api/registry/models/refinery", headers=live).status_code == 404
        assert "my-own" in {p["id"] for p in c.get("/api/products", headers=demo).json()}   # your work moved with it
        assert c.get("/api/registry/models/refinery", headers=demo).json()["active"]
        assert c.post("/api/ask", headers=demo, json={"question": Q}).json()["status"] == "answered"
        moved = c.get("/api/admin/audit", params={"action": "workspace.demo_moved", "workspace": "live"}).json()
        assert json.dumps(moved[0]["details"]).count("moved") >= 1
    with make_client(tmp_path) as c:                                                       # and only once
        assert c.get("/api/admin/audit", params={"action": "workspace.demo_moved", "workspace": "live"}).json().__len__() == 1
