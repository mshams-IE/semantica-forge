"""AMP step 0: validate the Workbench runtime and prerequisites."""
from __future__ import annotations

import os
import shutil
import sys

from _common import ROOT, fail

if sys.version_info < (3, 11):
    fail(f"Python 3.11 or newer is required; this runtime has {sys.version.split()[0]}. Choose a Python 3.11+ runtime.")
free_gb = shutil.disk_usage(ROOT).free / 1e9
if free_gb < 2:
    fail(f"at least 2 GB of free project disk space is needed; {free_gb:.1f} GB available")
static = ROOT / "backend" / "semantic_forge" / "static" / "index.html"
if not static.exists():
    fail("the prebuilt user interface is missing (backend/semantic_forge/static). Build it with `npm ci && npm run build` in frontend/ and commit it.")
links = os.environ.get("SF_PIP_FIND_LINKS")
if links and not os.path.isdir(links):
    fail(f"SF_PIP_FIND_LINKS points to {links}, which is not a directory")
print(f"runtime ok: Python {sys.version.split()[0]}, {free_gb:.1f} GB free, UI present, "
      f"{'offline wheelhouse ' + links if links else 'package index install'}")
