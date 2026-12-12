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
    b = sub.add_parser("backup", help="write a verified backup zip to <data dir>/backups")
    b.set_defaults(actor="cli")
    r = sub.add_parser("restore", help="restore a backup zip into the data directory (stop the application first)")
    r.add_argument("archive")
    r.add_argument("--force", action="store_true", help="move existing data aside instead of refusing")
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
        report = {"deployment_problems": problems,
                  "workspaces": {name: {"helios": v.helios.health(), "helios_error": v.helios.last_error}
                                 for name, v in svc.workspaces.items()}}
        print(json.dumps(report, indent=2, default=str))
        return 1 if problems or svc.helios.last_error else 0
    if args.cmd == "backup":
        from semantic_forge.services import backup
        svc = Services.build(s)
        print(backup.create(svc, "cli"))
        return 0
    if args.cmd == "restore":
        from pathlib import Path

        from semantic_forge.services import backup
        try:
            out = backup.restore(Path(args.archive), s.data_dir, helios_dir=s.helios_dir, force=args.force)
        except (FileExistsError, ValueError) as exc:
            print(f"restore refused: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(out, indent=2))
        return 0
    if args.cmd == "install-demo":
        from semantic_forge.demo import packs
        demo = Services.build(s).view("demo")          # always into the Demo workspace
        out = packs.install_all(demo, args.pack, "setup", rebuild=args.rebuild)
        demo.audit.record("setup", "demo.install", target=args.pack, details={"revision": out["revision"]})
        print(json.dumps(out, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
