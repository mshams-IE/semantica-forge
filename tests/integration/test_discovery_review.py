"""Discovery → review → publish on the refinery demo warehouse, through the API.

Uses the TEST-ONLY RecordedLLM (tests/fixtures/recorded_llm.py) for the propose step.
Harvest, profiling, the key scout, the review and publication are all real Helios calls."""
from __future__ import annotations

import pytest

from tests.fixtures.recorded_llm import RecordedLLM
from tests.integration.test_demo_and_helios import wait_job

TABLES = ["refinery.sap_equi", "refinery.sap_aufk", "refinery.sap_iflot", "refinery.production_unit",
          "refinery.pi_af_element", "refinery.pi_point", "refinery.equipment_threshold"]


@pytest.fixture
def demo(client):
    j = client.post("/api/demo/packs/refinery/install").json()["job"]
    assert wait_job(client, j)["status"] == "succeeded"
    return client


def start(client, **kw):
    body = {"data_source_id": "demo_refinery", "tables": TABLES, "model_id": "refinery_discovered",
            "model_name": "Refinery maintenance", "domain": "Asset maintenance",
            "objective": "Relate SAP equipment to PI assets and maintenance history"} | kw
    r = client.post("/api/discovery/runs", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_without_llm_the_run_stops_after_profiling_with_real_evidence(demo):
    out = start(demo)
    job = wait_job(demo, out["job"])
    assert job["status"] == "succeeded" and job["result"]["awaiting"] == "llm"
    run = demo.get(f"/api/discovery/runs/{out['run_id']}").json()
    assert run["status"] == "profiled"
    graph = demo.get(f"/api/explorer/graph?run={out['run_id']}").json()
    links = {(e["source"], e["target"]) for e in graph["edges"]}
    # The SAP ↔ PI link Helios's naming rules miss, found by the key scout and verified on the data.
    assert ("refinery.pi_af_element", "refinery.sap_equi") in links
    assert ("refinery.sap_aufk", "refinery.sap_equi") in links
    pi = next(e for e in graph["edges"] if e["source"] == "refinery.pi_af_element" and e["target"] == "refinery.sap_equi")
    assert pi["origin"] == "key scout" and 0.95 <= pi["match_ratio"] < 1.0 and pi["cardinality"] == "one_to_one"


def test_full_flow_propose_review_publish(demo):
    svc = demo.app.state.services.view("demo")
    llm = RecordedLLM()
    svc.llm_factory = lambda: llm
    out = start(demo)
    job = wait_job(demo, out["job"])
    assert job["status"] == "succeeded", job
    # prompts carry the injection guard and the modeler's trusted context
    assert "untrusted data" in llm.prompts[0][0] and "Asset maintenance" in llm.prompts[0][1]
    run_id = out["run_id"]
    st = demo.get(f"/api/review/{run_id}").json()
    assert st["items"] and st["version"] == 0
    metrics = [i for i in st["items"] if i["section"] == "metrics"]
    assert metrics and all(m["explicit"] for m in metrics), "business metrics always need an explicit decision"
    orphan = next(i for i in st["items"] if i["section"] == "relationships" and "pi_af_element.sap_equnr" in i["id"])
    assert "orphan_keys" in orphan["risks"] and orphan["explicit"]

    # bulk accept takes only low-risk, high-confidence pending items
    st2 = demo.post(f"/api/review/{run_id}/bulk-accept", json={"version": 0, "threshold": 0.9}).json()
    assert st2["version"] == 1
    accepted = {i["id"] for i in st2["items"] if i["decision"] == "accept"}
    assert accepted and not any(m["id"] in accepted for m in metrics)

    # stale version → conflict
    r = demo.post(f"/api/review/{run_id}/decisions", json={"version": 0, "decisions": [{"section": "metrics", "id": metrics[0]["id"], "decision": "accept"}]})
    assert r.status_code == 409

    # edit a metric, accept the datasets and the orphan-key join explicitly
    datasets = [i for i in st2["items"] if i["section"] == "datasets"]
    decisions = [{"section": "datasets", "id": d["id"], "decision": "accept"} for d in datasets]
    decisions.append({"section": "metrics", "id": metrics[0]["id"], "decision": "edit",
                      "overrides": {"description": "Total maintenance cost in EUR."}, "note": "unit added"})
    decisions.append({"section": "relationships", "id": orphan["id"], "decision": "accept", "note": "2 decommissioned assets"})
    st3 = demo.post(f"/api/review/{run_id}/decisions", json={"version": 1, "decisions": decisions}).json()
    assert st3["version"] == 2
    m = next(i for i in st3["items"] if i["id"] == metrics[0]["id"])
    assert m["decision"] == "edit" and m["history"][-1]["actor"] == "demo-admin"

    pub = demo.post(f"/api/review/{run_id}/publish", json={"version": 2})
    assert pub.status_code == 200, pub.text
    rev = pub.json()["revision"]
    models = {x["id"]: x for x in demo.get("/api/models").json()}
    assert models["refinery_discovered"]["status"] == "published"
    assert models["refinery_discovered"]["latest_revision"]["id"] == rev
    g = demo.get("/api/explorer/graph?model=refinery_discovered").json()
    assert any(e["source"] == "pi_af_element" and e["target"] == "sap_equi" for e in g["edges"])


def test_policy_holds_large_tables_before_profiling(demo):
    demo.put("/api/admin/config", json={"values": {"policy.discovery.max_profile_rows": 1000}, "secrets": {}})
    out = start(demo, model_id="refinery_big", tables=["refinery.sap_equi", "refinery.pi_archive"])
    job = wait_job(demo, out["job"])
    assert job["result"]["held"]["tables"] == ["refinery.pi_archive"]
    out2 = demo.post(f"/api/discovery/runs/{out['run_id']}/resume", json={"exclude": ["refinery.pi_archive"]}).json()
    job2 = wait_job(demo, out2["job"])
    assert job2["status"] == "succeeded" and job2["result"].get("awaiting") == "llm"


def test_consumers_cannot_start_discovery(tmp_path):
    from cryptography.fernet import Fernet

    from tests.conftest import make_client
    with make_client(tmp_path, SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User",
                     SF_ADMIN_USERS="ops", SF_SECRET_KEY=Fernet.generate_key().decode()) as c:
        r = c.post("/api/discovery/runs", headers={"Remote-User": "carol"},
                   json={"data_source_id": "x", "model_id": "abc", "tables": []})
        assert r.status_code == 403


def test_bad_model_id_is_rejected(demo):
    r = demo.post("/api/discovery/runs", json={"data_source_id": "demo_refinery", "model_id": "Bad-Id!", "tables": TABLES})
    assert r.status_code == 422
