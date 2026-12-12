"""Model registry and data product factory on the refinery demo model."""
from __future__ import annotations

import yaml

import pytest

from tests.integration.test_demo_and_helios import wait_job


@pytest.fixture
def demo(client):
    j = client.post("/api/demo/packs/refinery/install").json()["job"]
    assert wait_job(client, j)["status"] == "succeeded"
    return client


def test_registry_document_validate_import_diff_and_rollback(demo):
    info = demo.get("/api/registry/models/refinery").json()
    # the demo pack ships two revisions: curated, then one added metric (so diff and rollback have history)
    assert info["active"] and len(info["revisions"]) == 2 and info["revisions"][0]["active"]
    first = info["active"]
    seeded = demo.get(f"/api/registry/models/refinery/diff?a={info['revisions'][1]['id']}&b={first}").json()
    assert seeded["metrics"]["added"] == ["emergency_work_order_count"] and not seeded["metrics"]["removed"]
    text = demo.get("/api/registry/models/refinery/document").text
    doc = yaml.safe_load(text)
    assert doc["name"] == "refinery"
    v = demo.get("/api/registry/models/refinery/validate").json()
    assert v["valid"] and isinstance(v["warnings"], list)

    # import an edited copy as a new revision
    doc["metrics"] = [m for m in doc["metrics"] if m["name"] != "avg_reading"]
    doc["metrics"][0]["description"] = "Number of maintenance orders (all types)."
    r = demo.post("/api/registry/import", json={"text": yaml.safe_dump(doc), "model_id": "refinery", "name": "Refinery Intelligence (demo)",
                                                "data_source_id": "demo_refinery"})
    assert r.status_code == 200, r.text
    second = r.json()["revision"]
    info = demo.get("/api/registry/models/refinery").json()
    assert info["active"] == second and len(info["revisions"]) == 3

    d = demo.get(f"/api/registry/models/refinery/diff?a={first}&b={second}").json()
    assert d["metrics"]["removed"] == ["avg_reading"]
    assert d["metrics"]["changed"][0]["name"] == "work_order_count"

    # rollback = a new activation of the first revision; queries follow it
    r = demo.post("/api/registry/models/refinery/activate", json={"revision_id": first, "expected_sequence": info["active_sequence"]})
    assert r.status_code == 200 and r.json()["previous"] == second
    info = demo.get("/api/registry/models/refinery").json()
    assert info["active"] == first and len(info["activations"]) == 4
    from semantic_forge.security.identity import Identity, Role
    h = demo.app.state.services.view("demo").helios.facade(Identity("alice", frozenset({Role.CONSUMER}), "local"))
    assert h.query(["avg_reading"], model="refinery").records()      # the restored metric works again

    # a stale expected sequence is a conflict
    r = demo.post("/api/registry/models/refinery/activate", json={"revision_id": second, "expected_sequence": 1})
    assert r.status_code == 409


def test_invalid_import_is_refused(demo):
    r = demo.post("/api/registry/import", json={"text": "name: x\ndatasets: not-a-list\n", "model_id": "broken", "data_source_id": "demo_refinery"})
    assert r.status_code == 422 and "invalid Ossie" in r.text


def test_product_lifecycle_contract_versions_and_catalog(demo):
    r = demo.post("/api/products", json={"id": "equipment-health", "name": "Equipment health", "model_id": "refinery", "domain": "Asset maintenance",
                                         "datasets": ["v_equipment_reading", "sap_equi", "sap_iflot", "production_unit"]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "draft" and "readings_above_high_limit" in p["spec"]["metrics"]
    assert not any(c["ok"] for c in p["checks"] if c["id"] in ("owner", "freshness"))

    # not ready → approval refused with the missing items
    p = demo.post("/api/products/equipment-health/transition", json={"row_version": p["row_version"], "to": "discovery"}).json()
    p = demo.post("/api/products/equipment-health/transition", json={"row_version": p["row_version"], "to": "review"}).json()
    r = demo.post("/api/products/equipment-health/transition", json={"row_version": p["row_version"], "to": "approved"})
    assert r.status_code == 422 and "Owner and steward" in r.text

    # stale edits are refused; editing in review is allowed
    p = demo.patch("/api/products/equipment-health", json={"row_version": p["row_version"], "owner": "maint.lead", "steward": "data.steward",
        "spec": {"purpose": "Which equipment runs above approved limits, by unit.", "freshness": {"value": "1", "unit": "h"},
                 "access": [{"role": "refinery_ops", "access": "read", "description": "Ranger role for operations"}],
                 "quality": [{"dataset": "sap_equi", "field": "EQUNR", "rule": "unique", "description": "one row per equipment"},
                             {"dataset": "sap_equi", "field": "EQUNR", "rule": "not_null"}],
                 "business_rules": ["Readings with PI quality Bad are excluded."]}}).json()
    assert demo.patch("/api/products/equipment-health", json={"row_version": 0, "name": "x"}).status_code == 409
    assert p["contract"]["valid"], p["contract"]["errors"]
    contract = yaml.safe_load(p["contract"]["yaml"])
    assert contract["apiVersion"] == "v3.1.0" and contract["kind"] == "DataContract"
    sap = next(s for s in contract["schema"] if s["name"] == "sap_equi")
    assert any(q["metric"] == "duplicateValues" for q in next(pr for pr in sap["properties"] if pr["name"] == "EQUNR")["quality"])

    for to in ("approved", "published", "active"):
        r = demo.post("/api/products/equipment-health/transition", json={"row_version": p["row_version"], "to": to})
        assert r.status_code == 200, r.text
        p = r.json()
    assert p["status"] == "active" and p["spec"]["pinned_revision"]
    cat = demo.get("/api/catalog?q=limits").json()
    hit = next(c for c in cat if c["id"] == "equipment-health")
    assert hit["version"] == 1 and {c["id"] for c in cat} <= {"equipment-health", "pump-reliability"}

    # read-only once published; new version → edit → publish → compare
    assert demo.patch("/api/products/equipment-health", json={"row_version": p["row_version"], "name": "x"}).status_code == 422
    p = demo.post("/api/products/equipment-health/new-version", json={"row_version": p["row_version"]}).json()
    assert p["version"] == 2 and p["status"] == "draft"
    p = demo.patch("/api/products/equipment-health", json={"row_version": p["row_version"], "spec": {"freshness": {"value": "15", "unit": "m"}}}).json()
    for to in ("discovery", "review", "approved", "published"):
        p = demo.post("/api/products/equipment-health/transition", json={"row_version": p["row_version"], "to": to}).json()
    cmp = demo.get("/api/products/equipment-health/compare?a=1&b=2").json()
    assert "freshness" in cmp["spec_changes"] and "unit: m" in cmp["contract_diff"]
    j = demo.get("/api/products/equipment-health/contract?format=json&version=1")
    assert j.status_code == 200 and j.json()["dataProduct"] == "equipment-health"

    models = {m["id"]: m for m in demo.get("/api/registry/models").json()}
    assert models["refinery"]["products"][0]["id"] == "equipment-health"


def test_materialization_is_a_preview_not_an_execution(demo):
    p = demo.post("/api/products", json={"id": "wo-backlog", "model_id": "refinery", "datasets": ["sap_aufk", "sap_equi"],
                                         "metrics": ["open_work_order_count"]}).json()
    p = demo.patch("/api/products/wo-backlog", json={"row_version": p["row_version"],
                   "spec": {"materialization": {"mode": "view", "name": "dp_backlog", "dimensions": ["refinery.sap_equi.ABCKZ"]}}}).json()
    m = demo.get("/api/products/wo-backlog/materialization").json()
    assert m["enabled"] and m["sql"].startswith("-- proposed") and "CREATE VIEW dp_backlog" in m["sql"] and "LIMIT" not in m["sql"]


def test_consumers_cannot_create_products(tmp_path):
    from cryptography.fernet import Fernet

    from tests.conftest import make_client
    with make_client(tmp_path, SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User",
                     SF_ADMIN_USERS="ops", SF_SECRET_KEY=Fernet.generate_key().decode()) as c:
        r = c.post("/api/products", headers={"Remote-User": "carol"}, json={"id": "abc", "model_id": "x"})
        assert r.status_code == 403
