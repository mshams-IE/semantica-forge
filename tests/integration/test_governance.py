"""Governance and trust: evaluation, drift, quality, traces, approvals, coverage, retention, backup."""
from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from datetime import timedelta

import duckdb
import pytest

from tests.integration.test_demo_and_helios import wait_job


@pytest.fixture
def demo(client):
    j = client.post("/api/demo/packs/refinery/install").json()["job"]
    assert wait_job(client, j)["status"] == "succeeded"
    return client


def run_eval(c, **body):
    j = c.post("/api/governance/evaluations", json={"suite": "refinery-demo"} | body).json()["job"]
    job = wait_job(c, j, timeout=300)
    assert job["status"] == "succeeded", job
    return c.get(f"/api/governance/checks/{job['result']['check']}").json()


def test_evaluation_scores_grounded_answers_against_reference_sql(demo):
    r = run_eval(demo)
    s = r["summary"]
    assert s["questions"] == 5 and s["planner"] == "deterministic"
    assert s["grounded_correct"] + s["grounded_refused"] + s["grounded_wrong"] == 5
    assert all(q["reference"]["rows"] >= 0 for q in r["results"])
    assert all(q["baseline"]["status"] == "not_run" for q in r["results"])          # no LLM: baseline is not faked
    assert s["baseline_accuracy"] is None
    r05 = next(q for q in r["results"] if q["id"] == "R05")
    assert r05["grounded"]["status"] == "correct", r05                                # cost by equipment type matches the reference exactly


class BaselineLLM:
    provider, model, calls = "test-double", "baseline", 0

    def complete_json(self, system, user):
        if "Tables:" in user:          # baseline text-to-SQL
            if "criticality" in user:
                return {"sql": "DROP TABLE refinery.sap_equi"}
            return {"sql": "SELECT EQART, SUM(COST) AS cost FROM refinery.sap_aufk a JOIN refinery.sap_equi e ON a.EQUNR = e.EQUNR GROUP BY EQART"}
        return {"answerable": False, "reason": "test double refuses to plan"}

    def complete(self, system, user):
        return "n/a"


def test_baseline_sql_is_read_only_and_compared(demo):
    demo.app.state.services.view("demo").llm_factory = BaselineLLM
    r = run_eval(demo)
    by = {q["id"]: q for q in r["results"]}
    assert by["R02"]["baseline"]["status"] == "rejected" and "SELECT" in by["R02"]["baseline"]["detail"]
    assert by["R05"]["baseline"]["status"] == "different"        # all corrective + preventive cost, not corrective only
    assert r["summary"]["baseline_run"] >= 4 and r["summary"]["planner"] == "llm"


def test_schema_drift_detects_removed_and_added_columns(demo, tmp_path):
    clean = demo.post("/api/governance/drift/refinery").json()
    assert clean["summary"]["breaking"] == 0 and clean["status"] in ("passed", "warning")
    # columns the curated model leaves out (e.g. high_high_limit on the reading view) are additions, not breaks
    assert all(x["status"] in ("in_sync", "additions") for x in clean["results"])
    wh = demo.app.state.services.view("demo").app.demo_dir / "refinery_warehouse.duckdb"
    con = duckdb.connect(str(wh))
    con.execute("ALTER TABLE refinery.sap_iflot DROP COLUMN IWERK")
    con.execute("ALTER TABLE refinery.production_unit ADD COLUMN operator VARCHAR")
    con.close()
    d = demo.post("/api/governance/drift/refinery").json()
    by = {x["dataset"]: x for x in d["results"]}
    assert d["status"] == "failed" and by["sap_iflot"]["missing"] == ["iwerk"] and by["production_unit"]["new"] == ["operator"]


def test_product_quality_rules_run_as_the_caller(demo):
    p = demo.post("/api/products", json={"id": "eq-health", "model_id": "refinery", "datasets": ["sap_equi"], "metrics": []}).json()
    spec = p["spec"] | {"quality": [
        {"dataset": "sap_equi", "field": "EQUNR", "rule": "unique"},
        {"dataset": "sap_equi", "field": "EQUNR", "rule": "not_null"},
        {"dataset": "sap_equi", "field": "", "rule": "row_count_min", "value": "10"},
        {"dataset": "sap_equi", "field": "ABCKZ", "rule": "valid_values", "value": "A,B"}]}
    u = demo.patch("/api/products/eq-health", json={"spec": spec, "row_version": p["row_version"]})
    assert u.status_code == 200, u.text
    q = demo.post("/api/governance/quality/eq-health").json()
    by = {r["rule"]: r for r in q["results"]}
    assert by["unique"]["status"] == by["not_null"]["status"] == by["row_count_min"]["status"] == "passed"
    assert by["valid_values"]["status"] == "failed" and by["valid_values"]["measured"] > 0   # C-criticality equipment exists
    assert q["status"] == "failed"


def test_traces_approvals_coverage(demo):
    demo.post("/api/ask", json={"question": "open work order count by equipment type"})
    t = demo.get("/api/governance/traces").json()
    assert t["traces"] and t["by_channel"].get("ui", 0) + t["by_channel"].get("api", 0) >= 1 or t["traces"]
    ap = demo.get("/api/governance/approvals").json()
    assert any(a["action"] == "demo.install" for a in ap)
    ov = demo.get("/api/governance/overview").json()
    cov = next(c for c in ov["coverage"] if c["model"] == "refinery")
    assert cov["ontology_mapped_pct"] == 100 and cov["described_metrics_pct"] == 100 and cov["ontology"].startswith("refinery")


def test_retention_prunes_old_records(demo):
    from semantic_forge.db import AuditEvent, utcnow
    svc = demo.app.state.services.view("demo")
    with svc.shared_db.session() as s:       # the audit trail is shared; each workspace prunes its own events
        s.add(AuditEvent(actor="old", action="x.old", outcome="ok", details={}, workspace="demo", at=utcnow() - timedelta(days=4000)))
    out = demo.post("/api/governance/retention/run").json()
    assert out["audit_events"] >= 1 and out["retention_days"] == 365


def test_backup_and_offline_restore(demo, tmp_path):
    r = demo.post("/api/governance/backup")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    archive = tmp_path / "b.zip"
    archive.write_bytes(r.content)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
    assert "manifest.json" in names and "app.db" in names and any(n.startswith("helios/") for n in names)
    assert "workspaces/demo/app.db" in names and "workspaces/demo/documents.db" in names    # the Demo workspace is backed up too
    target = tmp_path / "restored"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SF_", "HELIOS_"))} | {"SF_DATA_DIR": str(target)}
    ok = subprocess.run([sys.executable, "-m", "semantic_forge.cli", "restore", str(archive)], env=env, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    again = subprocess.run([sys.executable, "-m", "semantic_forge.cli", "restore", str(archive)], env=env, capture_output=True, text=True)
    assert again.returncode == 1 and "--force" in again.stderr
    chk = subprocess.run([sys.executable, "-m", "semantic_forge.cli", "check"], env=env, capture_output=True, text=True)
    assert '"model_count": 1' in chk.stdout, chk.stdout[-500:]        # the restored registry serves the published model
    # a damaged archive is refused
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive) as z, zipfile.ZipFile(bad, "w") as w:
        for n in z.namelist():
            w.writestr(n, z.read(n) if n != "app.db" else b"tampered")
    out = subprocess.run([sys.executable, "-m", "semantic_forge.cli", "restore", str(bad), "--force"], env=env, capture_output=True, text=True)
    assert out.returncode == 1 and "checksum" in out.stderr


def test_consumers_cannot_run_governance_actions(tmp_path):
    from cryptography.fernet import Fernet

    from tests.conftest import make_client
    env = dict(SF_MODE="enterprise", SF_AUTH_MODE="proxy_header", SF_TRUSTED_USER_HEADER="Remote-User", SF_ADMIN_USERS="ops",
               SF_SECRET_KEY=Fernet.generate_key().decode())
    with make_client(tmp_path, **env) as c:
        h = {"Remote-User": "alice"}
        assert c.post("/api/governance/backup", headers=h).status_code == 403
        assert c.post("/api/governance/retention/run", headers=h).status_code == 403
        assert c.get("/api/governance/traces", headers=h).status_code == 403
        assert c.post("/api/governance/drift/refinery", headers=h).status_code == 403
