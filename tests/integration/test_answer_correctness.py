"""Answer correctness without an LLM: numbers, ordering, direction, top-N, values, time windows, and
every suggestion chip against its reference SQL (the shipped evaluation must pass)."""
from __future__ import annotations

import pytest

from tests.integration.test_demo_and_helios import wait_job


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    from tests.conftest import make_client
    import os
    saved = dict(os.environ)
    with make_client(tmp_path_factory.mktemp("correct")) as c:
        for pack in ("refinery", "telecom"):
            assert wait_job(c, c.post(f"/api/demo/packs/{pack}/install").json()["job"])["status"] == "succeeded"
        yield c
    os.environ.clear()
    os.environ.update(saved)


def ask(c, q, **kw):
    r = c.post("/api/ask", json={"question": q} | kw).json()
    assert r["status"] == "answered", r.get("message")
    return r


def test_metric_values_are_numbers_and_ranked_numerically(demo):
    r = ask(demo, "What was the corrective maintenance cost by equipment type?")
    vals = [row["corrective_maintenance_cost"] for row in r["rows"]]
    assert all(isinstance(v, int | float) for v in vals) and vals == sorted(vals, reverse=True)
    assert "ORDER BY corrective_maintenance_cost DESC" in r["sql"][0]                  # ranked in the database, before LIMIT
    assert "542,722.71" in r["answer"] and r["labels"]["EQART"] == "Equipment Type"


def test_lowest_means_ascending(demo):
    r = ask(demo, "Which regions had the lowest cell availability?")
    assert r["answer"].startswith("Lowest") and r["rows"][0]["region"] == "COAST"
    vals = [row["cell_availability_pct"] for row in r["rows"]]
    assert vals == sorted(vals)


def test_top_n_limits_the_ranking(demo):
    r = ask(demo, "top 5 sites by congested hours")
    assert len(r["rows"]) == 5 and r["plan"]["dimensions"][0].endswith(".site_id")
    full = ask(demo, "Which sites have the most congested hours?")
    assert [x["site_id"] for x in r["rows"]] == [x["site_id"] for x in full["rows"][:5]]


def test_values_and_time_windows_become_filters(demo):
    r = ask(demo, "Which pumps had bearing temperature readings above their approved high limit in the last 7 days?")
    f = {x["column"].split(".")[-1]: x for x in r["plan"]["filters"]}
    assert f["EQART"]["value"] == "PUMP" and f["attribute"]["value"] == "bearing_temperature" and f["ts"]["op"] == ">="
    assert r["plan"]["dimensions"][0].endswith(".EQKTX") and len(r["rows"]) == 4             # the four drifting pumps
    assert all(row["readings_above_high_limit"] > 0 for row in r["rows"])


def test_most_common_uses_synonyms(demo):
    r = ask(demo, "What are the most common failure modes on pumps?")
    assert r["plan"]["metrics"] == ["corrective_work_order_count"] and r["plan"]["dimensions"][0].endswith(".DAMAGE_CODE")


def test_metric_words_are_not_mistaken_for_dimensions(demo):
    r = ask(demo, "How many customers were affected by outages, by cause?")
    assert [d.split(".")[-1] for d in r["plan"]["dimensions"]] == ["cause"]


def test_near_miss_suggestions_share_a_word_with_the_question(demo):
    r = demo.post("/api/ask", json={"question": "what is the CEO salary"}).json()
    assert r["status"] == "refused" and r["suggestions"] == []


@pytest.mark.parametrize("suite", ["refinery-demo", "telecom-demo"])
def test_shipped_reference_suites_pass(demo, suite):
    job = wait_job(demo, demo.post("/api/governance/evaluations", json={"suite": suite}).json()["job"], timeout=300)
    chk = demo.get(f"/api/governance/checks/{job['result']['check']}").json()
    assert chk["status"] == "passed", [(r["id"], r["grounded"]) for r in chk["results"] if r["grounded"]["status"] != "correct"]


def test_every_suggestion_chip_is_answered(demo):
    for x in demo.get("/api/ask/suggestions").json():
        r = demo.post("/api/ask", json={"question": x["question"], "model": x["model"]}).json()
        assert r["status"] == "answered" and r["rows"], (x["question"], r.get("message"))


def test_unapplied_words_make_a_partial_answer(demo):
    r = ask(demo, "readings above high limit for vendor acme")
    assert r["partial"] is True and any("acme" in x for x in r["not_applied"])
    assert r["interpretation"].startswith("Readings above high limit") and "all time" in r["interpretation"]
    assert any(s["step"] == "interpret" and s["status"] == "partial" for s in r["steps"])
    full = ask(demo, "Which pumps had bearing temperature readings above their approved high limit in the last 7 days?")
    assert not full.get("partial") and "EQART = PUMP" in full["interpretation"]


def test_answer_becomes_a_draft_data_product(demo):
    a = ask(demo, "What are the most common failure modes on pumps?")
    p = demo.post("/api/products/from-answer", json={"trace_id": a["trace_id"]}).json()
    assert p["status"] == "draft" and p["model_id"] == "refinery" and p["spec"]["metrics"] == ["corrective_work_order_count"]
    assert set(p["spec"]["datasets"]) >= {"sap_aufk", "sap_equi"} and p["spec"]["example_questions"] == [a["question"]]
    assert any(q["rule"] == "not_null" and q["field"] == "DAMAGE_CODE" for q in p["spec"]["quality"])
    assert p["spec"]["filters"][0]["value"] == "PUMP"
    partial = ask(demo, "readings above high limit for vendor acme")
    q = demo.post("/api/products/from-answer", json={"trace_id": partial["trace_id"]}).json()
    assert "acme" not in q["name"].lower() and "acme" in q["spec"]["limitations"]
    refused = demo.post("/api/ask", json={"question": "what is the CEO salary"}).json()
    assert demo.post("/api/products/from-answer", json={"trace_id": refused["trace_id"]}).status_code == 422


def test_demo_pack_opens_with_products_history_and_checks(demo):
    prods = {p["id"]: p["status"] for p in demo.get("/api/products").json()}
    assert prods["pump-reliability"] == "published" and prods["maintenance-backlog"] == "review"
    p = demo.get("/api/products/pump-reliability").json()
    assert p["spec"]["pinned_revision"] and all(c["ok"] for c in p["checks"]) and p["contract"]["valid"]
    kinds = {(c["kind"], c["target"]) for c in demo.get("/api/governance/checks").json()}
    assert {("evaluation", "refinery-demo"), ("drift", "refinery"), ("quality", "pump-reliability")} <= kinds
    trail = [e for e in demo.get("/api/admin/audit", params={"limit": 500, "action": "product.transition"}).json() if e.get("target") == "pump-reliability" and e["action"] == "product.transition"]
    assert {e["actor"] for e in trail} >= {"demo-modeler", "demo-reviewer"}      # separation of duties, visibly


def test_overview_and_governance_report_the_same_coverage_and_live_mcp(demo):
    ov = demo.get("/api/overview").json()
    gov = demo.get("/api/governance/overview").json()
    assert ov["semantic_coverage"] == gov["semantic_coverage"] and ov["semantic_coverage"] is not None
    mcp = next(n for n in demo.get("/api/connections").json()["nodes"] if n["id"] == "mcp")
    assert mcp["status"] == "untested" and mcp["configured"] and "0 live tokens" in mcp["role"]
    demo.post("/api/agents/tokens", json={"name": "ops-bot", "days": 7})
    mcp = next(n for n in demo.get("/api/connections").json()["nodes"] if n["id"] == "mcp")
    assert mcp["status"] == "ok" and mcp["tokens"] == 1
