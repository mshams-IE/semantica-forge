"""Security behaviour: fail-closed startup, authentication, roles, secret leakage, headers."""
from __future__ import annotations

import pytest

from tests.conftest import make_client


def test_enterprise_mode_refuses_local_auth(tmp_path):
    with pytest.raises(SystemExit, match="refused to start"):
        make_client(tmp_path, SF_MODE="enterprise", SF_AUTH_MODE="local")


def test_enterprise_mode_requires_external_secret_key(tmp_path):
    with pytest.raises(SystemExit, match="SF_SECRET_KEY"):
        make_client(tmp_path, SF_MODE="enterprise", SF_AUTH_MODE="proxy_header",
                    SF_TRUSTED_USER_HEADER="Remote-User", SF_ADMIN_USERS="ops")


def _proxy(tmp_path):
    from cryptography.fernet import Fernet
    return make_client(tmp_path, SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User",
                       SF_TRUSTED_PROXY_SECRET="proxy-shared-secret", SF_ADMIN_USERS="ops",
                       SF_SECRET_KEY=Fernet.generate_key().decode())


def test_proxy_header_requires_the_proxy_secret(tmp_path):
    with _proxy(tmp_path) as c:
        assert c.get("/api/me", headers={"Remote-User": "mallory"}).status_code == 401
        r = c.get("/api/me", headers={"Remote-User": "alice", "X-SF-Proxy-Secret": "proxy-shared-secret"})
        assert r.status_code == 200 and r.json()["username"] == "alice"
        assert c.get("/api/me", headers={"X-SF-Proxy-Secret": "proxy-shared-secret"}).status_code == 401


def test_consumers_cannot_reach_admin_endpoints_and_denials_are_audited(tmp_path):
    with _proxy(tmp_path) as c:
        h = {"Remote-User": "alice", "X-SF-Proxy-Secret": "proxy-shared-secret"}
        assert c.get("/api/admin/config", headers=h).status_code == 403
        admin = {"Remote-User": "ops", "X-SF-Proxy-Secret": "proxy-shared-secret"}
        audit = c.get("/api/admin/audit", headers=admin).json()
        assert any(e["action"] == "access.denied" and e["actor"] == "alice" for e in audit)


def test_secrets_are_not_returned_or_logged(tmp_path, caplog):
    with _proxy(tmp_path) as c:
        admin = {"Remote-User": "ops", "X-SF-Proxy-Secret": "proxy-shared-secret"}
        r = c.put("/api/admin/config", headers=admin, json={"values": {"llm.provider": "openai", "llm.base_url": "https://llm.example/v1"},
                                                             "secrets": {"llm.api_key": "sk-must-not-leak-42"}})
        assert r.status_code == 200, r.text
        assert "sk-must-not-leak-42" not in r.text
        assert "sk-must-not-leak-42" not in c.get("/api/admin/config", headers=admin).text
        assert "sk-must-not-leak-42" not in c.get("/api/admin/audit", headers=admin).text
        assert "sk-must-not-leak-42" not in caplog.text


def test_security_headers_and_no_store(client):
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors" in r.headers["Content-Security-Policy"]
    assert r.headers["Cache-Control"] == "no-store"


def test_schema_browsing_rejects_injection(client):
    r = client.get("/api/sources/default/tables", params={"database": "x; DROP TABLE y"})
    assert r.status_code in (404, 422)


def test_redaction_scrubs_url_credentials():
    from semantic_forge.security.redaction import redact, scrub_text
    assert "hunter2" not in scrub_text("postgresql://bob:hunter2@db/x")
    assert redact({"password": "p", "nested": {"api_key": "k"}, "ok": "fine"}) == {"password": "***", "nested": {"api_key": "***"}, "ok": "fine"}


def test_workbench_header_fallback_is_demo_only(tmp_path):
    from cryptography.fernet import Fernet

    from tests.conftest import make_client
    with make_client(tmp_path / "d", SF_AUTH_MODE="workbench", SF_LOCAL_USER="deployer") as c:
        assert c.get("/api/me").json()["username"] == "deployer"                     # demo: no header → deployer
        assert c.get("/api/me", headers={"Remote-User": "alice", "Remote-User-Perm": "RW"}).json()["username"] == "alice"


def test_workbench_header_is_required_in_enterprise(tmp_path):
    from cryptography.fernet import Fernet

    from tests.conftest import make_client
    with make_client(tmp_path / "e", SF_MODE="enterprise", SF_AUTH_MODE="workbench", SF_ADMIN_USERS="ops",
                     SF_SECRET_KEY=Fernet.generate_key().decode()) as c:
        assert c.get("/api/me").status_code == 401                                      # enterprise: never
