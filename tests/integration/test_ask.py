"""Ask Enterprise Data: grounded answers, refusals, multi-fact plans, product scope, traces."""
from __future__ import annotations

import pytest

from tests.integration.test_demo_and_helios import wait_job


@pytest.fixture
def demo(client):
    for pack in ("refinery", "telecom"):
        j = client.post(f"/api/demo/packs/{pack}/install").json()["job"]
        assert wait_job(client, j)["status"] == "succeeded"
    return client


def test_keyword_planner_answers_with_evidence(demo):
    r = demo.post("/api/ask", json={"question": "Overdue work order count by production unit name"}).json()
    assert r["status"] == "answered", r
    assert r["model"] == "refinery" and r["planner"] == "deterministic"
    assert r["plan"]["metrics"] == ["overdue_work_order_count"] and r["plan"]["dimensions"] == ["refinery.production_unit.unit_name"]
    assert len(r["rows"]) == 6 and r["chart"]["type"] == "bar"
    ev = r["evidence"]
    assert ev["definitions"][0]["expression"].startswith("SUM(") and "refinery.sap_iflot" in ev["tables"]
    assert ev["identity"]["user"] == "demo-admin" and ev["revision"]
    assert [s["step"] for s in r["steps"]][:4] == ["scope", "search", "resolve", "compile"]
    t = demo.get(f"/api/traces/{r['trace_id']}").json()
    assert t["status"] == "answered" and "INNER JOIN" in t["sql"][0]


def test_unanswerable_question_is_refused_not_guessed(demo):
    r = demo.post("/api/ask", json={"question": "What is the weather in Dubai tomorrow?"}).json()
    assert r["status"] == "refused" and "metric" in r["message"].lower() and not r.get("sql")


def test_model_scoping_picks_the_right_domain(demo):
    r = demo.post("/api/ask", json={"question": "Cell availability by region"}).json()
    assert r["status"] == "answered" and r["model"] == "telecom"
    worst = min(r["rows"], key=lambda x: x["cell_availability_pct"])
    assert worst["region"] == "COAST"


class PlannerLLM:
    """Test double for the planner: returns a fixed plan spanning two facts."""
    provider, model, calls = "test-double", "planner", 0

    def complete_json(self, system, user):
        self.calls += 1
        return {"answerable": True, "metrics": ["overdue_work_order_count", "readings_above_high_limit"],
                "dimensions": ["refinery.sap_equi.EQART"], "filters": [], "order_by": ["-overdue_work_order_count"], "assumptions": ["test"]}

    def complete(self, system, user):
        return "Pumps lead both overdue orders and limit exceedances."


def test_cross_fact_question_runs_as_a_visible_multi_query_plan(demo):
    demo.app.state.services.view("demo").llm_factory = PlannerLLM
    r = demo.post("/api/ask", json={"question": "Compare overdue work and threshold exceedances by equipment type", "model": "refinery"}).json()
    assert r["status"] == "answered" and r["combined"] and len(r["sql"]) == 2
    assert any(s["step"] == "plan" for s in r["steps"])
    row = next(x for x in r["rows"] if x["EQART"] == "PUMP")
    assert row["overdue_work_order_count"] is not None and row["readings_above_high_limit"] > 0
    assert r["answer"].startswith("Pumps")


class BadPlannerLLM(PlannerLLM):
    def complete_json(self, system, user):
        return {"answerable": True, "metrics": ["invented_metric"], "dimensions": [], "filters": []}


def test_hallucinated_semantics_are_rejected(demo):
    demo.app.state.services.view("demo").llm_factory = BadPlannerLLM
    r = demo.post("/api/ask", json={"question": "anything", "model": "refinery"}).json()
    assert r["status"] == "refused" and "invented_metric" in r["message"]


def test_product_scope_limits_metrics(demo):
    p = demo.post("/api/products", json={"id": "backlog", "model_id": "refinery", "datasets": ["sap_aufk", "sap_equi"], "metrics": ["open_work_order_count"]}).json()
    r = demo.post("/api/ask", json={"question": "open work order count", "product": "backlog"}).json()
    assert r["status"] == "error" and "only published products" in r["message"]
    _ = p


def test_traces_are_private_to_their_user(tmp_path):
    from cryptography.fernet import Fernet

    from tests.conftest import make_client
    with make_client(tmp_path, SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User",
                     SF_ADMIN_USERS="ops", SF_SECRET_KEY=Fernet.generate_key().decode()) as c:
        r = c.post("/api/ask", headers={"Remote-User": "alice"}, json={"question": "revenue by month"}).json()
        assert r["status"] == "refused"          # nothing published: refused, never guessed
        assert c.get(f"/api/traces/{r['trace_id']}", headers={"Remote-User": "bob"}).status_code == 404
        assert c.get(f"/api/traces/{r['trace_id']}", headers={"Remote-User": "alice"}).status_code == 200


def test_reference_suggestions_come_from_installed_packs(demo):
    s = demo.get("/api/ask/suggestions").json()
    assert {x["model"] for x in s} == {"refinery", "telecom"} and all(x["question"] for x in s)


def test_reference_questions_are_answered_or_honestly_refused(demo):
    """Every keyword-planner answer to a reference question must be grounded; refusals are acceptable, guesses are not."""
    answered = 0
    for x in demo.get("/api/ask/suggestions").json():
        r = demo.post("/api/ask", json={"question": x["question"], "model": x["model"]}).json()
        assert r["status"] in ("answered", "refused"), (x, r.get("message"))
        if r["status"] == "answered":
            answered += 1
            assert r["evidence"]["definitions"] and r["sql"]
    print("reference questions answered by the deterministic planner:", answered)
    assert answered >= 4
