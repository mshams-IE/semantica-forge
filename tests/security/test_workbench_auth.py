"""Sign-in through the Cloudera AI Workbench application proxy, and the first-administrator rule."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from cryptography.fernet import Fernet

from tests.conftest import make_client

WB = {"CDSW_PROJECT_ID": "p-1"}            # what Workbench sets; selects the workbench sign-in by default


def h(user, perm="RW"):
    return {"Remote-User": user, "Remote-User-Perm": perm}


def test_workbench_identity_is_the_default_on_workbench_and_first_user_is_admin(tmp_path):
    with make_client(tmp_path, **WB) as c:
        first = c.get("/api/me", headers=h("mohamed.shams")).json()
        assert first["auth_method"] == "workbench" and "admin" in first["roles"] and first["first_admin"] is True
        second = c.get("/api/me", headers=h("colleague")).json()
        assert second["roles"] == ["consumer"] and second["first_admin"] is False
        again = c.get("/api/me", headers=h("mohamed.shams")).json()
        assert "admin" in again["roles"]
        assert c.get("/api/me", headers=h("intruder", "Unauthorized")).status_code == 403
        assert c.get("/api/me").json()["auth_method"] == "workbench-fallback"   # demo only: no header → deployer (401 in enterprise)
        events = c.get("/api/admin/audit", headers=h("mohamed.shams")).json()
        assert any(e["action"] == "roles.bootstrap_admin" and e["target"] == "mohamed.shams" for e in events)


def test_configured_admins_switch_the_first_user_rule_off(tmp_path):
    with make_client(tmp_path, SF_ADMIN_USERS="boss", **WB) as c:
        assert c.get("/api/me", headers=h("first")).json()["roles"] == ["consumer"]
        assert "admin" in c.get("/api/me", headers=h("boss")).json()["roles"]


def test_enterprise_first_admin_must_be_a_project_editor(tmp_path):
    env = dict(SF_MODE="enterprise", SF_SECRET_KEY=Fernet.generate_key().decode(), **WB)
    with make_client(tmp_path, **env) as c:
        assert c.get("/api/me", headers=h("viewer", "RO")).json()["roles"] == ["consumer"]   # read-only users never claim it
        assert "admin" in c.get("/api/me", headers=h("editor", "RW")).json()["roles"]
        assert c.get("/api/me", headers=h("editor2", "RW")).json()["roles"] == ["consumer"]  # once only


def test_first_admin_is_claimed_exactly_once_under_concurrency(tmp_path):
    with make_client(tmp_path, **WB) as c:
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda i: c.get("/api/me", headers=h(f"user{i}")).json(), range(8)))
        assert sum("admin" in r["roles"] for r in results) == 1


def test_local_development_keeps_one_local_user(tmp_path):
    with make_client(tmp_path) as c:                                          # not on Workbench
        me = c.get("/api/me").json()
        assert me["username"] == "demo-admin" and me["auth_method"] == "local" and "admin" in me["roles"]


def test_the_deployer_is_administrator_on_workbench(tmp_path, monkeypatch):
    """The AMP setup job records who deployed it (PROJECT_OWNER / HADOOP_USER_NAME); that person is admin, nobody else claims it."""
    from semantic_forge.app_settings import record_deployer
    monkeypatch.setenv("PROJECT_OWNER", "mohamed.shams")
    record_deployer(tmp_path / "data")
    monkeypatch.delenv("PROJECT_OWNER")
    with make_client(tmp_path, **WB) as c:
        assert c.get("/api/me", headers=h("colleague")).json()["roles"] == ["consumer"]         # first sign-in rule is off
        me = c.get("/api/me", headers=h("mohamed.shams")).json()
        assert "admin" in me["roles"] and me["username"] == "mohamed.shams"
        roles = c.get("/api/admin/roles", headers=h("mohamed.shams")).json()
        assert any(r["username"] == "mohamed.shams" and r["granted_by"] == "deployed the AMP" for r in roles)
