"""AMP step 0: validate the Workbench runtime and find a package source.

Air-gapped projects need no settings: a wheelhouse shipped in the project (the air-gap
release) is found, its checksums and Python compatibility are verified here, and step 1
installs from it with no network access.
"""

import os
import sys
from pathlib import Path

try:
    AMP = Path(__file__).resolve().parent
except NameError:  # Workbench runs job and application scripts in an interactive kernel: there is no __file__
    AMP = Path(os.environ.get("CDSW_PROJECT_DIR") or os.getcwd()) / "amp"
if str(AMP) not in sys.path:
    sys.path.insert(0, str(AMP))
import shutil

from _common import ROOT, fail
from _install_source import detect, validate_wheelhouse

print(f"Semantic Forge AMP — runtime check (Python {sys.version.split()[0]}, {sys.platform})", flush=True)
if sys.version_info[:2] != (3, 11):
    if sys.version_info < (3, 11):
        fail(f"Python 3.11 is required; this runtime has {sys.version.split()[0]}. Choose the 'Python 3.11 JupyterLab Standard' runtime.")
    print(f"warning: tested on Python 3.11; this runtime has {sys.version.split()[0]}. An offline wheelhouse built for 3.11 will not install here.")
free_gb = shutil.disk_usage(ROOT).free / 1e9
if free_gb < 2:
    fail(f"at least 2 GB of free project disk space is needed; {free_gb:.1f} GB available")
if not (ROOT / "backend" / "semantic_forge" / "static" / "index.html").exists():
    fail("the prebuilt user interface is missing (backend/semantic_forge/static). Use the release archive or rebuild it with `npm ci && npm run build` in frontend/.")

src = detect()
print(f"package source: {src.describe()}", flush=True)
if src.kind == "none":
    fail("no way to install Python packages.\n  " + "\n  ".join(src.notes) + "\n\nFix one of these, then rerun this job:\n"
         "  • Air-gapped: build the release on a connected machine with offline/make_release.sh and use that archive for this\n"
         "    project, or upload its wheelhouse-*.zip into the project root (no settings needed).\n"
         "  • Internal mirror: set PIP_INDEX_URL (and PIP_TRUSTED_HOST if needed) in the project's environment variables.")
if src.kind == "wheelhouse":
    problems = validate_wheelhouse(src.where)
    if problems:
        fail("the offline wheelhouse cannot install this version:\n  - " + "\n  - ".join(problems[:20])
             + ("\n  …" if len(problems) > 20 else ""))
    print("wheelhouse verified: checksums match and every pinned package has a wheel for this runtime", flush=True)
space = "plenty of" if free_gb > 1e5 else f"{free_gb:.1f} GB"   # some Workbench file systems report a placeholder size
print(f"runtime ok: {space} free disk, user interface present", flush=True)
