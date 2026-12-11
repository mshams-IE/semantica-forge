"""``semantic-forge`` command: serve, migrate, check, install-demo."""
from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="semantic-forge")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="run the application on SF_HOST:SF_PORT (CDSW_APP_PORT on Workbench)")
    sub.add_parser("migrate", help="create or upgrade the application database (idempotent)")
    sub.add_parser("check", help="validate deployment settings and Helios configuration")
    d = sub.add_parser("install-demo", help="build a demo pack and publish its curated model")
    d.add_argument("pack", nargs="?", default="refinery")
    d.add_argument("--rebuild", action="store_true")
    args = p.parse_args(argv)

    from semantic_forge.app_settings import get_app_settings
    from semantic_forge.logging_setup import configure_logging
    s = get_app_settings()
    configure_logging(s.log_level)
    if args.cmd == "serve":
        import uvicorn

        from semantic_forge.main import create_app
        uvicorn.run(create_app(s), host=s.host, port=s.port, proxy_headers=True, forwarded_allow_ips="*", log_config=None)
        return 0
    if args.cmd == "migrate":
        from semantic_forge.migrations import upgrade
        s.data_dir.mkdir(parents=True, exist_ok=True)
        upgrade(s.db_url)
        print("application database is at the latest revision")
        return 0
    from semantic_forge.services.container import Services
    problems = s.problems()
    if args.cmd == "check":
        svc = Services.build(s)
        report = {"deployment_problems": problems, "helios": svc.helios.health(), "helios_error": svc.helios.last_error}
        print(json.dumps(report, indent=2, default=str))
        return 1 if problems or svc.helios.last_error else 0
    if args.cmd == "install-demo":
        from semantic_forge.demo import packs
        svc = Services.build(s)
        out = packs.install(args.pack, demo_dir=s.demo_dir, runtime=svc.helios, config=svc.config, actor="setup", rebuild=args.rebuild)
        svc.audit.record("setup", "demo.install", target=args.pack, details={"revision": out["revision"]})
        print(json.dumps(out, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
