"""Browser end-to-end checks of the built UI (skipped when Playwright or a browser is missing).

Runs the real application in demo mode on a free port, installs the demo pack through the
UI, and checks every built page renders without console errors in both themes."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time

import pytest

pw = pytest.importorskip("playwright.sync_api")
BROWSER = os.environ.get("SF_E2E_BROWSER") or shutil.which("google-chrome") or shutil.which("chromium")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    if not BROWSER:
        pytest.skip("no Chrome/Chromium for end-to-end tests")
    port = _free_port()
    data = tmp_path_factory.mktemp("e2e")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SF_", "HELIOS_"))}
    env.update(SF_DATA_DIR=str(data), SF_PORT=str(port), SF_HOST="127.0.0.1")
    proc = subprocess.Popen([sys.executable, "-m", "semantic_forge.cli", "serve"], env=env, cwd=data,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    yield base
    proc.terminate()
    proc.wait(10)


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_demo_flow_and_pages(server):
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        errors: list[str] = []
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(server + "/")
        page.get_by_text("Finish setting up Semantic Forge").wait_for()
        page.goto(server + "/sources")
        page.get_by_role("button", name="Install demo pack").first.click()
        page.get_by_text("Installed").first.wait_for(timeout=60000)
        page.goto(server + "/")
        page.get_by_role("heading", name="Your semantic estate").wait_for()
        assert page.get_by_text("Refinery Intelligence (demo)").count() >= 1
        page.get_by_role("button", name="Data products").click()
        assert "Owned, versioned products" in page.inner_text("main")
        # discovery without an LLM: harvest and profile run, the SAP-PI join is verified on the data
        page.goto(server + "/discovery")
        page.get_by_label("Database").select_option("refinery")
        page.get_by_label("Model id").fill("refinery_e2e")
        for t in ("sap_equi", "sap_aufk", "pi_af_element", "pi_point"):
            page.locator("label.chip", has_text=t).first.click()
        page.get_by_role("button", name="Start discovery").click()
        page.get_by_text("Profiled with real evidence").wait_for(timeout=90000)
        page.get_by_role("link", name="Explore graph").first.click()
        page.locator(".tnode").first.wait_for()
        assert page.locator(".tnode").count() == 4 and page.locator(".react-flow__edge").count() >= 3
        page.goto(server + "/review")
        page.get_by_text("Nothing to review yet").wait_for()
        # data product from the workbench, then the registry
        page.goto(server + "/products?new=1")
        page.get_by_label("Product id").fill("e2e-product")
        page.get_by_role("button", name="Create draft").click()
        page.get_by_role("heading", name="e2e-product").wait_for()
        page.get_by_role("tab", name="Contract").click()
        page.get_by_text("valid against the ODCS schema").wait_for()
        page.goto(server + "/registry")
        page.get_by_text("valid Ossie").wait_for()
        assert page.locator(".tl-item.active").count() == 1
        for path, heading in [("/admin", "Configuration center"), ("/setup", "Set up Semantic Forge"), ("/ontology", "Business meaning, versioned"), ("/governance", "Governance and trust"), ("/products", "Governed data products")]:
            page.goto(server + path)
            page.get_by_role("heading", name=heading).wait_for()
        page.goto(server + "/admin")
        page.get_by_role("tab", name="Impala").click()
        page.get_by_label("Caller identity").wait_for()
        # keyboard: on a fresh page the skip link is the first focusable element
        page.goto(server + "/")
        page.get_by_role("heading", name="Your semantic estate").wait_for()
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.textContent") == "Skip to content"
        page.evaluate("localStorage.setItem('sf-theme','light')")
        page.reload()
        assert page.evaluate("document.documentElement.dataset.theme") == "light"
        # reduced motion: the animated flows are not rendered at all
        ctx = b.new_context(reduced_motion="reduce", viewport={"width": 1440, "height": 900})
        calm = ctx.new_page()
        calm.goto(server + "/")
        calm.get_by_role("heading", name="Your semantic estate").wait_for()
        calm.wait_for_timeout(500)
        assert calm.locator("animateMotion").count() == 0
        page.goto(server + "/")
        page.wait_for_timeout(800)
        assert page.locator("animateMotion").count() > 0
        page.goto(server + "/sources")
        page.get_by_role("button", name="DuckDB demo: healthy").wait_for()
        b.close()
        assert errors == []


def test_ask_page_answers_with_evidence(server):
    """Runs after the demo flow installed the refinery pack in this module's server."""
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        errors: list[str] = []
        page = b.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(server + "/ask")
        page.get_by_label("Your question").fill("Overdue work order count by production unit name")
        page.get_by_role("button", name="Ask").click()
        page.get_by_text("Definitions used").wait_for(timeout=30000)
        page.locator(".result-chart canvas").first.wait_for()
        page.get_by_role("button", name="Show the SQL Helios compiled").click()
        page.get_by_text("INNER JOIN").first.wait_for()
        page.get_by_label("Your question").fill("what is the weather tomorrow")
        page.get_by_role("button", name="Ask").click()
        page.get_by_text("Not answerable from approved semantics").wait_for(timeout=30000)
        if os.environ.get("E2E_SHOTS_DIR"):
            page.screenshot(path=os.path.join(os.environ["E2E_SHOTS_DIR"], "ask.png"), full_page=True)
        assert not errors, errors
        b.close()


def test_agent_center_token_tester_and_monitoring(server):
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        errors: list[str] = []
        page = b.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(server + "/agents")
        page.get_by_role("tab", name="Tokens").click()
        page.get_by_label("Name").fill("e2e copilot")
        page.get_by_role("button", name="Create token").click()
        page.get_by_text("Copy your token now").wait_for()
        token = page.locator(".token-secret").inner_text()
        assert token.startswith("sfpat_")
        page.get_by_role("tab", name="Connect").click()
        page.get_by_text(token[:20], exact=False).first.wait_for()
        page.get_by_role("tab", name="Tester").click()
        page.get_by_role("button", name="Run as me").click()
        page.locator(".badge.ok", has_text="ok").wait_for(timeout=30000)
        page.get_by_role("tab", name="Tool catalog").click()
        page.get_by_text("runs SQL as caller").first.wait_for()
        page.get_by_role("tab", name="Monitoring").click()
        page.locator(".agent-traffic").wait_for()
        page.wait_for_timeout(1200)
        if os.environ.get("E2E_SHOTS_DIR"):
            page.screenshot(path=os.path.join(os.environ["E2E_SHOTS_DIR"], "agents.png"), full_page=True)
        page.get_by_role("tab", name="Tokens").click()
        page.get_by_role("button", name="Revoke").first.click()
        page.get_by_role("button", name="Revoke now").click()
        page.get_by_text("revoked", exact=True).first.wait_for()
        assert not errors, errors
        b.close()


def test_ontology_studio_and_documents(server):
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        errors: list[str] = []
        page = b.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(server + "/sources")
        page.get_by_role("heading", name="Demo packs").first.wait_for()
        page.wait_for_timeout(800)
        if page.get_by_role("button", name="Install demo pack").count():
            page.get_by_role("button", name="Install demo pack").first.click()
        page.get_by_text("Installed").first.wait_for(timeout=60000)
        page.goto(server + "/ontology")
        page.locator(".orbit-node").first.wait_for(timeout=60000)
        page.get_by_role("button", name="MaintenanceWorkOrder, event", exact=False).press("Enter")
        page.get_by_text("Mapped to").first.wait_for()
        if os.environ.get("E2E_SHOTS_DIR"):
            page.wait_for_timeout(600)
            page.screenshot(path=os.path.join(os.environ["E2E_SHOTS_DIR"], "ontology.png"), full_page=True)
        page.get_by_role("tab", name="Mappings").click()
        page.locator(".mf-row").first.wait_for()
        if os.environ.get("E2E_SHOTS_DIR"):
            page.screenshot(path=os.path.join(os.environ["E2E_SHOTS_DIR"], "mappings.png"), full_page=True)
        page.get_by_role("tab", name="Taxonomy").click()
        page.get_by_role("button", name="Pump").click()
        page.get_by_role("tab", name="Knowledge graph").click()
        page.get_by_text("does not include it").wait_for()
        page.goto(server + "/documents")
        page.get_by_role("button", name="bearing temperature inspection").click()
        page.locator(".id-chip.ok").first.wait_for(timeout=30000)
        page.locator(".link-graph").wait_for()
        if os.environ.get("E2E_SHOTS_DIR"):
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(os.environ["E2E_SHOTS_DIR"], "documents.png"), full_page=True)
        page.get_by_role("button", name="P-999Z spare").click()
        page.locator(".id-chip.bad").first.wait_for()
        assert not errors, errors
        b.close()


def test_governance_evaluation_drift_traces_and_backup(server, tmp_path):
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        errors: list[str] = []
        ctx = b.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(server + "/sources")
        page.get_by_role("heading", name="Demo packs").first.wait_for()
        page.wait_for_timeout(800)
        if page.get_by_role("button", name="Install demo pack").count():
            page.get_by_role("button", name="Install demo pack").first.click()
        page.get_by_text("Installed").first.wait_for(timeout=60000)
        page.goto(server + "/governance")
        page.get_by_role("tab", name="Evaluations").click()
        page.get_by_role("button", name="Run evaluation").click()
        page.get_by_text("Grounded (approved semantics)").wait_for(timeout=120000)
        page.get_by_role("button", name="Detail").first.click()
        page.get_by_role("tab", name="Schema drift").click()
        page.locator(".target-grid .card", has_text="Refinery Intelligence (demo)").get_by_role("button", name="Scan").click()
        page.get_by_role("cell", name="sap_equi", exact=True).first.wait_for()
        page.get_by_role("tab", name="Query traces").click()
        page.locator("table.data tbody tr").first.click()
        page.get_by_text("Trace ").first.wait_for()
        page.get_by_role("tab", name="Approval trail").click()
        page.get_by_text("demo.install").first.wait_for()
        page.get_by_role("tab", name="Trust overview").click()
        page.locator(".gauge").first.wait_for()
        page.wait_for_timeout(1300)
        if os.environ.get("E2E_SHOTS_DIR"):
            page.screenshot(path=os.path.join(os.environ["E2E_SHOTS_DIR"], "governance.png"), full_page=True)
        page.get_by_role("tab", name="Backup and retention").click()
        with page.expect_download() as dl:
            page.get_by_role("button", name="Create and download backup").click()
        assert dl.value.suggested_filename.endswith(".zip")
        assert not errors, errors
        b.close()
