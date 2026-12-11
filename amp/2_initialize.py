"""AMP step 2: migrate the application database, initialize the Helios registry and
artifact directories, optionally install the demo pack, and validate the configuration."""
from __future__ import annotations

import json
import os
import sys

from _common import project_defaults

project_defaults()
from semantic_forge.app_settings import get_app_settings
from semantic_forge.services.container import Services

s = get_app_settings()
problems = s.problems()
if problems:
    print("Deployment settings need attention before the application can start:\n  - " + "\n  - ".join(problems), file=sys.stderr)
    sys.exit(1)
svc = Services.build(s)   # runs migrations, creates directories, opens (and creates) the Helios registry
print("application database and Helios registry ready at", s.data_dir)
if os.environ.get("SF_INSTALL_DEMO", "true").lower() == "true":
    from semantic_forge.demo import packs
    out = packs.install("refinery", demo_dir=s.demo_dir, runtime=svc.helios, config=svc.config, actor="amp-setup")
    svc.audit.record("amp-setup", "demo.install", target="refinery", details={"revision": out["revision"]})
    print("demo pack installed:", json.dumps({k: out[k] for k in ("model", "revision")}))
health = svc.helios.health()
print("Helios:", json.dumps(health, default=str))
if svc.helios.last_error:
    print("Helios configuration problem (fix it in Admin and settings after launch):", svc.helios.last_error)
