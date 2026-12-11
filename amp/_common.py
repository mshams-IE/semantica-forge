"""Helpers shared by the AMP task scripts. Every step is idempotent and safe to rerun."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"


def run(cmd: list[str], **kw) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def env_default(name: str, value: str) -> None:
    if not os.environ.get(name):
        os.environ[name] = value


def project_defaults() -> None:
    """Defaults that keep all state inside the project (persistent across restarts)."""
    project = Path(os.environ.get("CDSW_PROJECT_DIR", ROOT))
    env_default("SF_DATA_DIR", str(project / "semantic-forge-data"))
    env_default("HELIOS_DATA_DIR", str(project / "semantic-forge-data" / "helios"))
    if os.environ.get("CDSW_PROJECT_ID") or os.environ.get("CDSW_PROJECT_DIR"):
        # On Workbench, let Helios read the platform's own variables (IMPALA_*, WORKLOAD_*, ATLAS_*, INFERENCE_*)
        # when present; everything else is configured in the application's Admin and settings.
        env_default("HELIOS_PROFILE", "workbench")


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)
