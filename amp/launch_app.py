"""AMP application entry point: one process on the Workbench application port."""

import os
import sys
from pathlib import Path

try:
    AMP = Path(__file__).resolve().parent
except NameError:  # Workbench runs job and application scripts in an interactive kernel: there is no __file__
    AMP = Path(os.environ.get("CDSW_PROJECT_DIR") or os.getcwd()) / "amp"
if str(AMP) not in sys.path:
    sys.path.insert(0, str(AMP))
from _common import project_defaults

project_defaults()
os.environ.setdefault("SF_HOST", "127.0.0.1")
if os.environ.get("CDSW_APP_PORT"):
    os.environ["SF_PORT"] = os.environ["CDSW_APP_PORT"]


def apply_ca_bundle() -> None:
    """Trust the enterprise CA bundle configured in the UI (TLS and trust), merged with the
    default public roots, for every outbound client in this process."""
    from semantic_forge.app_settings import get_app_settings
    from semantic_forge.db import ConfigEntry, Database
    from semantic_forge.migrations import upgrade
    s = get_app_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    upgrade(s.db_url)
    with Database(s.db_url).session() as session:
        row = session.get(ConfigEntry, "app.tls.ca_bundle")
        path = row.value if row else None
    if not path or not Path(path).is_file():
        return
    import certifi
    merged = s.data_dir / "ca-bundle-merged.pem"
    merged.write_text(Path(certifi.where()).read_text() + "\n" + Path(path).read_text())
    for var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        os.environ[var] = str(merged)
    print("trusting enterprise CA bundle", path, flush=True)


apply_ca_bundle()
# Run the server in its own process. Workbench executes this script inside an interactive kernel
# that already runs an asyncio event loop, so uvicorn cannot start its loop in this process.
# The kernel cell blocks while the server runs, which keeps the application alive.
import subprocess

print(f"starting Semantic Forge on {os.environ['SF_HOST']}:{os.environ.get('SF_PORT', '8100')}", flush=True)
code = subprocess.call([sys.executable, "-m", "semantic_forge.cli", "serve"], env=os.environ.copy())
if code:
    raise SystemExit(f"Semantic Forge exited with status {code}; see the log above")
