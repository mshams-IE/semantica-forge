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
