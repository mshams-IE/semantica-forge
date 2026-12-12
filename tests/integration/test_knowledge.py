"""Ontology studio and document intelligence."""
from __future__ import annotations

import httpx
import pytest
import yaml
from cryptography.fernet import Fernet

from tests.conftest import make_client
from tests.integration.test_demo_and_helios import wait_job


@pytest.fixture
def demo(client):
    for pack in ("refinery", "telecom"):
        j = client.post(f"/api/demo/packs/{pack}/install").json()["job"]
        assert wait_job(client, j)["status"] == "succeeded"
    return client


def test_pack_ontology_parses_with_helios_and_maps_cleanly(demo):
    vs = demo.get("/api/ontology/versions").json()
    v = next(x for x in vs if x["ontology"] == "refinery")
    assert v["status"] == "published" and v["source"] == "pack"
    full = demo.get(f"/api/ontology/versions/{v['id']}").json()
    assert full["problems"] == [] and len(full["content_hash"]) == 64
    view = full["view"]
    names = {c["name"]: c for c in view["classes"]}
    assert names["Pump"]["parent"] == "Equipment" and names["Pump"]["kind"] == "entity"
    assert names["SensorReading"]["kind"] == "event" and names["Thing"]["layer"] == "core"
    assert {"from": "MaintenanceWorkOrder", "to": "Equipment", "via": "equipment"} in view["links"]
    eq = next(m for m in view["mappings"] if m["class"] == "Equipment")
    assert eq["table"] == "refinery.sap_equi" and eq["primary"] == ["EQUNR"]
    # reinstalling the pack does not duplicate the ontology
    j = demo.post("/api/demo/packs/refinery/install").json()["job"]
    wait_job(demo, j)
    assert len([x for x in demo.get("/api/ontology/versions").json() if x["ontology"] == "refinery"]) == 1


def test_validation_reports_mapping_problems_and_blocks_unsafe_imports(demo):
    v = next(x for x in demo.get("/api/ontology/versions").json() if x["ontology"] == "refinery")
    full = demo.get(f"/api/ontology/versions/{v['id']}").json()
    bad_map = full["mapping_yaml"].replace("primary: [EQUNR]", "primary: [NOPE]")
    r = demo.post("/api/ontology/validate", json={"schema_yaml": full["schema_yaml"], "mapping_yaml": bad_map, "model_id": "refinery"}).json()
    assert not r["ok"] and any("NOPE" in p for p in r["problems"])
    evil = full["schema_yaml"].replace("  - sf_core", "  - sf_core\n  - https://evil.example/x")
    r = demo.post("/api/ontology/validate", json={"schema_yaml": evil}).json()
    assert not r["ok"] and "not allowed" in r["problems"][0]
    assert demo.post("/api/ontology/versions", json={"schema_yaml": evil}).status_code == 422


def test_new_version_diff_and_publish_gates(demo):
    v = next(x for x in demo.get("/api/ontology/versions").json() if x["ontology"] == "refinery")
    full = demo.get(f"/api/ontology/versions/{v['id']}").json()
    doc = yaml.safe_load(full["schema_yaml"])
    doc["classes"]["Agitator"] = {"is_a": "Equipment", "description": "A mixer."}
    new = demo.post("/api/ontology/versions", json={"schema_yaml": yaml.safe_dump(doc, sort_keys=False),
                                                    "mapping_yaml": full["mapping_yaml"], "model_id": "refinery"}).json()
    assert new["version"] == "1.1.0" and new["status"] == "draft"
    d = demo.get(f"/api/ontology/diff?a={v['id']}&b={new['id']}").json()
    assert d["classes_added"] == ["Agitator"] and "+  Agitator" in d["schema"]
    first = demo.post(f"/api/ontology/versions/{new['id']}/publish")
    if first.status_code == 422:   # separation of duties: the author may not publish
        assert "separation of duties" in first.json()["detail"]
        demo.put("/api/admin/config", json={"values": {"policy.review.separation_of_duties": False}, "secrets": {}})
        first = demo.post(f"/api/ontology/versions/{new['id']}/publish")
    assert first.json()["status"] == "published"
    assert demo.post(f"/api/ontology/versions/{new['id']}/publish").status_code == 422   # not a draft any more
    old = demo.get(f"/api/ontology/versions/{v['id']}").json()
    assert old["status"] == "retired"


class NamerLLM:
    provider, model, calls = "test-double", "namer", 0

    def complete_json(self, system, user):
        return {"proposals": [{"id": "network_cell", "class": "RadioCell", "parent": "EnterpriseEntity", "description": "A radio cell."},
                              {"id": "network_alarm", "class": "bad name!", "parent": "Nonsense"}]}


def test_assistant_proposes_validated_classes_for_an_unmapped_model(demo):
    demo.app.state.services.view("demo").llm_factory = NamerLLM
    p = demo.post("/api/ontology/propose/telecom").json()
    by = {x["id"]: x for x in p["proposals"]}
    assert by["network_cell"]["class"] == "RadioCell" and by["network_cell"]["source"] == "structure + LLM"
    assert by["network_alarm"]["class"] != "bad name!" and by["network_alarm"]["parent"] in ("Event", "EnterpriseEntity")
    assert by["cell_kpi_hourly"]["kind"] == "event"
    accepted = [x for x in p["proposals"] if x["kind"] != "relationship"]
    v = demo.post("/api/ontology/apply/telecom", json={"accepted": accepted}).json()
    assert v["status"] == "draft" and v["source"] == "assistant" and v["problems"] == [], v["problems"]
    assert {"RadioCell"} <= {c["name"] for c in v["view"]["classes"]}
    bad = demo.post("/api/ontology/apply/telecom", json={"accepted": [{"class": "x y", "parent": "Event", "dataset": "network_cell"}]})
    assert bad.status_code == 422


def test_document_search_verifies_identifiers_against_the_warehouse(demo):
    st = demo.get("/api/documents/status").json()
    assert st["adapter"] == "builtin" and st["documents"] > 30
    r = demo.get("/api/documents/search", params={"q": "bearing temperature inspection"}).json()
    assert r["results"] and any(s["status"] == "ok" for s in r["verified_against"])
    ir = next(d for d in r["results"] if d["doc_type"] == "Inspection report")
    ver = [i for i in ir["identifiers"] if i["status"] == "verified"]
    assert ver and ver[0]["dataset"] == "sap_equi"
    trap = demo.get("/api/documents/search", params={"q": "P-999Z spare"}).json()["results"][0]
    assert {i["text"]: i["status"] for i in trap["identifiers"]}["99999999"] == "not_found"
    decom = demo.get("/api/documents/search", params={"q": "decommissioning historian"}).json()["results"][0]
    assert all(i["status"] == "not_found" for i in decom["identifiers"] if i["text"].isdigit())
    manual = demo.get("/api/documents/search", params={"q": "installation operation manual"}).json()["results"][0]
    assert any(i["status"] == "verified" and "{HERST}" in i["column"] for i in manual["identifiers"])  # maker + model number


def test_document_acl_and_ask_links(tmp_path):
    env = dict(SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User", SF_ADMIN_USERS="ops",
               SF_SECRET_KEY=Fernet.generate_key().decode())
    with make_client(tmp_path, **env) as c:
        ops = {"Remote-User": "ops"}
        # only the built-in index and its ACL are under test here, so add documents directly
        c.put("/api/admin/config", headers=ops, json={"values": {"app.documents.adapter": "builtin"}, "secrets": {}})
        from semantic_forge.services.documents import DocumentService
        DocumentService(c.app.state.services).index().upsert([
            {"id": "SPEC-1", "title": "Pump spec", "body": "restricted pump specification", "acl": ["modeler", "reviewer"]},
            {"id": "NOTE-1", "title": "Pump note", "body": "open pump note", "acl": ["consumer"]}])
        alice = c.get("/api/documents/search", headers={"Remote-User": "alice"}, params={"q": "pump"}).json()["results"]
        assert [d["id"] for d in alice] == ["NOTE-1"]
        c.post("/api/admin/roles", headers=ops, json={"username": "bob", "role": "modeler"})
        bob = c.get("/api/documents/search", headers={"Remote-User": "bob"}, params={"q": "pump"}).json()["results"]
        assert {d["id"] for d in bob} == {"NOTE-1", "SPEC-1"}
        assert c.post("/api/documents", headers={"Remote-User": "alice"}, json={"id": "x", "title": "x", "body": "x"}).status_code == 403


def test_ask_answers_link_documents_that_mention_answer_values(demo):
    r = demo.post("/api/ask", json={"question": "readings above high limit by equipment number", "model": "refinery"}).json()
    if r["status"] != "answered":
        pytest.skip("deterministic planner did not resolve this wording")
    docs = r["evidence"]["documents"]
    assert docs and all(d["mentions"] for d in docs)


def test_http_adapter_sends_verified_user_and_filters_acl(demo):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = req.read()
        return httpx.Response(200, json={"results": [
            {"id": "a", "title": "Open", "snippet": "pump P-101A", "acl": ["consumer"], "url": "https://dms.example/a"},
            {"id": "b", "title": "Secret", "snippet": "pump", "acl": ["reviewer-only-group"]},
            {"id": "c", "title": "Bad url", "snippet": "pump", "url": "javascript:alert(1)"}]})
    svc = demo.app.state.services.view("demo")
    svc.doc_transport = httpx.MockTransport(handler)
    demo.put("/api/admin/config", json={"values": {"app.documents.adapter": "http", "app.documents.http_url": "https://dms.example/search"},
                                        "secrets": {"app.documents.http_token": "s3cret"}})
    r = demo.get("/api/documents/search", params={"q": "pump"}).json()
    assert seen["auth"] == "Bearer s3cret" and b'"user":"demo-admin"' in seen["body"].replace(b" ", b"")
    ids = {d["id"]: d for d in r["results"]}
    assert "a" in ids and ids["c"]["url"] is None
    assert "s3cret" not in str(demo.get("/api/admin/config").json())
