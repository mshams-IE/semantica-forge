"""One command for projects that were uploaded rather than created as an AMP.

    python amp/setup_all.py            # in a Workbench session terminal, from the project root

Runs the AMP steps 0 → 1 → 2 in order (each is idempotent) and then creates or restarts the
'Semantic Forge' application through the Workbench API (cmlapi). If the API is not available
or the call is refused, it prints the exact settings to create the application by hand.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

AMP = Path(__file__).resolve().parent
APP = {"name": "Semantic Forge", "subdomain": "semantic-forge", "script": "amp/launch_app.py", "kernel": "python3",
       "cpu": 2, "memory": 8}

for step in ("0_check_runtime.py", "1_install_dependencies.py", "2_initialize.py"):
    print(f"\n=== {step} ===", flush=True)
    rc = subprocess.run([sys.executable, str(AMP / step)], cwd=AMP.parent).returncode
    if rc:
        sys.exit(f"\n{step} failed (exit {rc}); fix the message above and rerun: python amp/setup_all.py")


def manual(reason: str) -> None:
    print(f"\nCould not create the application automatically ({reason}). Create it once by hand:\n"
          "  Applications → New Application\n"
          f"    Name: {APP['name']}    Subdomain: {APP['subdomain']}\n"
          f"    Script: {APP['script']}    Kernel/Runtime: the same Python 3.11 runtime as this session\n"
          f"    Resources: {APP['cpu']} vCPU / {APP['memory']} GiB    Allow unauthenticated access: OFF\n"
          "    Environment: copy the project's SF_* settings (SF_MODE, SF_AUTH_MODE, SF_SECRET_KEY, …)")


print("\n=== application ===", flush=True)
project_id = os.environ.get("CDSW_PROJECT_ID")
if not project_id:
    manual("not running inside a Workbench session")
    sys.exit(0)
try:
    import cmlapi
    client = cmlapi.default_client()
    existing = client.list_applications(project_id, search_filter=json.dumps({"subdomain": APP["subdomain"]})).applications
    if existing:
        client.restart_application(project_id, existing[0].id)
        print(f"restarted the existing application '{existing[0].name}'")
    else:
        body = cmlapi.CreateApplicationRequest(
            name=APP["name"], subdomain=APP["subdomain"], script=APP["script"], kernel=APP["kernel"], cpu=APP["cpu"],
            memory=APP["memory"], bypass_authentication=False, environment={"TASK_TYPE": "START_APPLICATION"},
            runtime_identifier=os.environ.get("ML_RUNTIME_IDENTIFIER") or os.environ.get("RUNTIME_IDENTIFIER") or None)
        app = client.create_application(body, project_id)
        print(f"created and started the application '{app.name}' — open it from the project's Applications page")
except ImportError:
    manual("cmlapi is not installed in this runtime")
except Exception as exc:  # noqa: BLE001 - any API refusal falls back to the manual steps
    manual(f"{type(exc).__name__}: {str(exc)[:200]}")
