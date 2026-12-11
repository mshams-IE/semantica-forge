"""The AMP specification file is valid for the documented fields and points at real scripts."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_project_metadata_is_valid():
    meta = yaml.safe_load((ROOT / ".project-metadata.yaml").read_text())
    for key in ("name", "description", "author", "specification_version", "prototype_version", "date", "tasks"):
        assert meta.get(key) not in (None, ""), key
    assert len(meta["name"]) <= 200 and len(meta["description"]) <= 2048 and len(meta["author"]) <= 64
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta["date"])
    labels = set()
    for t in meta["tasks"]:
        if t["type"] == "create_job":
            assert re.fullmatch(r"[a-z0-9_-]+", t["entity_label"]) and (ROOT / t["script"]).is_file()
            labels.add(t["entity_label"])
        elif t["type"] == "run_job":
            assert t["entity_label"] in labels, "run_job must follow its create_job"
        elif t["type"] == "start_application":
            assert re.fullmatch(r"[a-z0-9-]+", t["subdomain"]) and (ROOT / t["script"]).is_file()
            assert t.get("bypass_authentication") is False
    assert meta["tasks"][-1]["type"] == "start_application"
    for name, spec in meta["environment_variables"].items():
        assert set(spec) <= {"default", "description", "required"}, name


def test_setup_is_one_job_and_env_is_bootstrap_only():
    meta = yaml.safe_load((ROOT / ".project-metadata.yaml").read_text())
    assert [t["type"] for t in meta["tasks"]] == ["create_job", "run_job", "start_application"]   # one session start before the app
    assert set(meta["environment_variables"]) == {"SF_MODE", "SF_AUTH_MODE", "SF_TRUSTED_USER_HEADER", "SF_ADMIN_USERS", "SF_SECRET_KEY"}
    setup = (ROOT / "amp" / "setup.py").read_text()
    for step in ("0_check_runtime.py", "1_install_dependencies.py", "2_initialize.py"):
        assert step in setup and (ROOT / "amp" / step).is_file()


def test_entry_scripts_run_without_dunder_file():
    """Workbench runs job and application scripts in an interactive kernel, where __file__ is undefined."""
    import ast
    meta = yaml.safe_load((ROOT / ".project-metadata.yaml").read_text())
    entries = {t["script"] for t in meta["tasks"] if "script" in t} | {"amp/setup_all.py", "amp/0_check_runtime.py",
                                                                        "amp/1_install_dependencies.py", "amp/2_initialize.py"}
    for script in entries:
        tree = ast.parse((ROOT / script).read_text())
        guarded = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and any(isinstance(h.type, ast.Name) and h.type.id == "NameError" for h in node.handlers):
                guarded |= {id(n) for b in node.body for n in ast.walk(b)}
        bare = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "__file__" and id(n) not in guarded]
        assert not bare, f"{script} uses __file__ unguarded at lines {bare}"
        assert "from __future__" not in (ROOT / script).read_text(), script


def test_launcher_runs_the_server_in_a_child_process():
    """Workbench applications run inside a kernel with an asyncio loop already running: uvicorn
    must not be started in that process (RuntimeError: Runner.run() cannot be called from a running event loop)."""
    src = (ROOT / "amp" / "launch_app.py").read_text()
    assert "subprocess.call" in src and '"semantic_forge.cli", "serve"' in src
    assert "import uvicorn" not in src and "uvicorn.run" not in src and 'main(["serve"])' not in src
