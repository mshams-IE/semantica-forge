"""AMP step 2: migrate the application database, initialize the Helios registry and
artifact directories, optionally install the demo pack, and validate the configuration."""

import os
import sys
from pathlib import Path

try:
    AMP = Path(__file__).resolve().parent
except NameError:  # Workbench runs job and application scripts in an interactive kernel: there is no __file__
    AMP = Path(os.environ.get("CDSW_PROJECT_DIR") or os.getcwd()) / "amp"
if str(AMP) not in sys.path:
    sys.path.insert(0, str(AMP))
import json

from _common import project_defaults

project_defaults()
from semantic_forge.app_settings import get_app_settings
from semantic_forge.services.container import Services

s = get_app_settings()
problems = s.problems()
if problems:
    print("Deployment settings need attention before the application can start:\n  - " + "\n  - ".join(problems), file=sys.stderr)
    sys.exit(1)
from semantic_forge.app_settings import record_deployer

deployer = record_deployer(s.data_dir)   # the setup job runs as the person who deployed the AMP
print("deployed by:", ", ".join(deployer) or "unknown (not on Workbench)", "→ default administrator" if deployer and not s.admin_users else "")
svc = Services.build(s)   # runs migrations, creates directories, opens (and creates) the Helios registry
print("application database and Helios registry ready at", s.data_dir)
from semantic_forge.demo import packs

demo = svc.view("demo")   # demo packs live in the Demo workspace: synthetic data, never mixed with Live
already = "refinery" in packs.installed_ids(svc.config)
wanted = os.environ.get("SF_INSTALL_DEMO", "true").lower() == "true"
if already:
    print("demo pack already installed in the Demo workspace (reset it from Admin → Workspaces)")
elif wanted:
    out = packs.install_all(demo, "refinery", "amp-setup")
    demo.audit.record("amp-setup", "demo.install", target="refinery", details={"revision": out["revision"]})
    print("demo pack installed in the Demo workspace:", json.dumps({k: out[k] for k in ("model", "revision")}))
else:
    print("demo pack not installed (SF_INSTALL_DEMO=false); an administrator can add it from Admin → Workspaces")
health = svc.helios.health()
print("Helios:", json.dumps(health, default=str))
if svc.helios.last_error:
    print("Helios configuration problem (fix it in Admin and settings after launch):", svc.helios.last_error)
