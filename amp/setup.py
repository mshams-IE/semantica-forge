"""AMP setup job: every installation step in ONE Workbench job (one session start).

Runs 0_check_runtime → 1_install_dependencies → 2_initialize in order and stops at the first
failure with that step's message. Every step is idempotent, so the job can simply be rerun.
The individual scripts stay available for running a single step by hand.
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
import subprocess
import time

STEPS = [("0_check_runtime.py", "Check the runtime and the package source"),
         ("1_install_dependencies.py", "Install dependencies"),
         ("2_initialize.py", "Initialize the database, Helios registry and demo data")]

t0 = time.monotonic()
for i, (script, title) in enumerate(STEPS, start=1):
    print(f"\n━━━ Step {i}/{len(STEPS)}: {title} ━━━", flush=True)
    t = time.monotonic()
    rc = subprocess.run([sys.executable, str(AMP / script)], cwd=AMP.parent).returncode
    if rc:
        print(f"\n✗ Step {i} ({script}) failed with exit code {rc}. Fix the message above and rerun this job; "
              "completed steps are skipped or repeated safely.", file=sys.stderr, flush=True)
        sys.exit(rc)
    print(f"✓ Step {i} done in {time.monotonic() - t:.0f}s", flush=True)
print(f"\nSemantic Forge is set up ({time.monotonic() - t0:.0f}s). The application starts next.", flush=True)
