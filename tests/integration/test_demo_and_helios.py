"""End to end on the embedded Helios with the refinery demo pack (no external services)."""
from __future__ import annotations

import time

import pytest


def wait_job(client, job_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("succeeded", "failed", "cancelled"):
            return j
        time.sleep(0.3)
    raise AssertionError("job did not finish")


@pytest.fixture
def demo(client):
    r = client.post("/api/demo/packs/refinery/install")
    assert r.status_code == 200
    job = wait_job(client, r.json()["job"])
    assert job["status"] == "succeeded", job
    return client


def test_demo_install_publishes_a_valid_ossie_model(demo):
    models = demo.get("/api/models").json()
    m = next(m for m in models if m["id"] == "refinery")
    assert m["status"] == "published" and m["revisions"] == 2
    assert m["counts"]["datasets"] == 5 and m["counts"]["metrics"] == 12 and m["counts"]["relationships"] == 4


def test_overview_is_computed_from_real_state(demo):
    o = demo.get("/api/overview").json()
    assert o["available"] and o["totals"]["published_models"] == 1
    assert o["totals"]["fields"] > 30 and 0 < o["semantic_coverage"] <= 1
    assert any(a["action"] == "demo.install" for a in o["activity"])


def test_governed_query_compiles_multi_hop_joins(demo):
    svc = demo.app.state.services.view("demo")
    from semantic_forge.security.identity import Identity, Role
    h = svc.helios.facade(Identity("alice", frozenset({Role.CONSUMER}), "local"))
    r = h.query(["overdue_work_order_count"], ["refinery.production_unit.unit_name"], model="refinery")
    assert "INNER JOIN refinery.sap_iflot" in r.sql and len(r.records()) == 6


def test_unknown_metric_is_refused(demo):
    from helios_semantic import HeliosError
    from semantic_forge.security.identity import Identity, Role
    h = demo.app.state.services.view("demo").helios.facade(Identity("alice", frozenset({Role.CONSUMER}), "local"))
    with pytest.raises(HeliosError):
        h.query(["readings_above_threshold_typo"], model="refinery")


def test_cross_fact_request_is_refused_not_guessed(demo):
    from helios_semantic import HeliosError
    from semantic_forge.security.identity import Identity, Role
    h = demo.app.state.services.view("demo").helios.facade(Identity("alice", frozenset({Role.CONSUMER}), "local"))
    with pytest.raises(HeliosError, match="fact"):
        h.query(["overdue_work_order_count", "readings_above_high_limit"], model="refinery")


def test_service_identity_connection_is_refused_outside_demo(tmp_path, demo_warehouse):
    """A non-demo connection in service mode cannot run user queries: Helios's fail-closed rule."""
    from helios_cortex import Caller, IdentityMode
    from helios_cortex.data_authorization import (
        DataAction,
        DataPolicy,
        DataResource,
        EngineIdentityAuthorizer,
    )
    from semantic_forge.services.helios_runtime import DemoDataAuthorizer
    policy = DataPolicy(platform=DemoDataAuthorizer({"demo_refinery"}, EngineIdentityAuthorizer()))
    real = policy.can_access(Caller("alice"), DataResource("warehouse", identity_mode=IdentityMode.SERVICE), DataAction.QUERY_EXECUTE)
    assert not real.allowed
    demo = policy.can_access(Caller("alice"), DataResource("demo_refinery", identity_mode=IdentityMode.SERVICE), DataAction.QUERY_EXECUTE)
    assert demo.allowed


def test_state_survives_restart(tmp_path):
    from tests.conftest import make_client
    with make_client(tmp_path) as c:
        j = c.post("/api/demo/packs/refinery/install").json()["job"]
        assert wait_job(c, j)["status"] == "succeeded"
        c.put("/api/admin/config", json={"values": {"policy.query.row_limit": 500}, "secrets": {}})
    with make_client(tmp_path) as c2:
        assert any(m["id"] == "refinery" for m in c2.get("/api/models").json())
        f = {x["key"]: x for x in c2.get("/api/admin/config").json()["fields"]}
        assert f["policy.query.row_limit"]["value"] == 500
        assert c2.get("/api/sources").json()["connections"][0]["name"] == "demo_refinery"


def test_llm_test_reports_missing_provider(client):
    r = client.post("/api/admin/config/test/llm").json()
    assert r["status"] == "failed" and "provider" in r["checks"][0]["detail"].lower()


def test_llm_test_diagnoses_unreachable_endpoint(client):
    r = client.post("/api/admin/config/test/llm", json={"values": {"llm.provider": "openai", "llm.base_url": "http://127.0.0.1:9/v1",
                                                                   "llm.model": "x", "llm.timeout_seconds": 3}, "secrets": {}}).json()
    assert r["status"] == "failed"
    assert any(c["hint"] for c in r["checks"] if c["status"] == "failed")


def test_connection_map_reports_state_without_secrets(client):
    client.put("/api/admin/config", json={"values": {"llm.provider": "openai", "llm.base_url": "https://llm.example/v1", "llm.model": "m"},
                                          "secrets": {"llm.api_key": "sk-map-secret-123"}})
    r = client.get("/api/connections", headers={"X-SF-Workspace": "live"})
    assert r.status_code == 200 and "sk-map-secret-123" not in r.text
    nodes = {n["id"]: n for n in r.json()["nodes"]}
    assert nodes["llm"]["configured"] and nodes["llm"]["host"] == "llm.example" and nodes["llm"]["status"] == "untested"
    assert nodes["conn:default"]["status"] == "off" and nodes["registry"]["host"] == "embedded SQLite"
    demo = {n["id"]: n for n in client.get("/api/connections", headers={"X-SF-Workspace": "demo"}).json()["nodes"]}
    assert demo["conn:default"]["status"] == "live_only" and demo["llm"]["configured"]      # the LLM is shared; warehouses are not


def test_telecom_pack_answers_governed_questions(client):
    j = client.post("/api/demo/packs/telecom/install").json()["job"]
    assert wait_job(client, j)["status"] == "succeeded"
    from semantic_forge.security.identity import Identity, Role
    h = client.app.state.services.view("demo").helios.facade(Identity("alice", frozenset({Role.CONSUMER}), "local"))
    rows = h.query(["cell_availability_pct"], ["telecom.network_site.region"], model="telecom").records()
    worst = min(rows, key=lambda r: r["cell_availability_pct"])
    assert worst["region"] == "COAST"          # the storm outage shows up through the semantic layer
    assert h.query(["customers_affected"], ["telecom.network_outage.cause"], model="telecom").records()
    assert any(m["name"] == "Network Intelligence (demo)" for m in h.models() if "name" in m) or h.models()
