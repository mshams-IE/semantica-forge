"""AMP step 1: install pinned dependencies (from an index, an internal mirror via
PIP_INDEX_URL, or an offline wheelhouse via SF_PIP_FIND_LINKS) and the application."""
from __future__ import annotations

import os
import sys

from _common import BACKEND, run

pip = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off"]
links = os.environ.get("SF_PIP_FIND_LINKS")
offline = ["--no-index", "--find-links", links] if links else []
run(pip + offline + ["-r", str(BACKEND / "requirements.lock")])
run(pip + offline + ["--no-deps", "--no-build-isolation", str(BACKEND)] if links else pip + ["--no-deps", str(BACKEND)])
run([sys.executable, "-c", "import helios_semantic, helios_cloudera, semantic_forge; print('installed', semantic_forge.__version__)"])
