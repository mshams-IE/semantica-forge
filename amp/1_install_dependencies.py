"""AMP step 1: install the pinned dependencies and the application.

The package source is detected (see _install_source.py): the project's offline wheelhouse,
an internal mirror, or the public index. With a wheelhouse pip runs with --no-index, so it
never touches the network. Reruns are skipped when nothing changed.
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
from _common import BACKEND, fail, run
from _install_source import _project, detect, lock_fingerprint, validate_wheelhouse

src = detect()
print(f"installing from {src.describe()}", flush=True)
if src.kind == "none":
    fail("no package source; see the output of job '0 — Check the runtime'")

marker = _project() / ".semantic-forge-installed"   # the project home persists across sessions, like ~/.local
fp = lock_fingerprint()
if marker.exists() and marker.read_text().strip() == fp and os.environ.get("SF_FORCE_REINSTALL", "").lower() != "true":
    try:
        import helios_semantic  # noqa: F401
        import semantic_forge
        print(f"already installed (semantic-forge {semantic_forge.__version__}, dependencies unchanged); set SF_FORCE_REINSTALL=true to reinstall")
        sys.exit(0)
    except ImportError:
        pass

env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
pip = [sys.executable, "-m", "pip", "install", "--progress-bar", "off"]
if src.kind == "wheelhouse":
    problems = validate_wheelhouse(src.where)
    if problems:
        fail("the offline wheelhouse is incomplete:\n  - " + "\n  - ".join(problems[:20]))
    env |= {"PIP_NO_INDEX": "1", "PIP_FIND_LINKS": src.where}
    source = ["--no-index", "--find-links", src.where]
    # build tools for installing the application itself, from the wheelhouse too
    run(pip + source + ["setuptools", "wheel"], env=env)
elif src.kind == "mirror":
    source = ["--index-url", src.where]
else:
    source = []
run(pip + source + ["-r", str(BACKEND / "requirements.lock")], env=env)
run(pip + source + ["--no-deps", "--no-build-isolation", str(BACKEND)], env=env)
run([sys.executable, "-c", "import helios_semantic, helios_cloudera, semantic_forge; print('installed semantic-forge', semantic_forge.__version__)"], env=env)
marker.write_text(fp)
