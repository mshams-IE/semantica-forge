"""The application's services, built once at startup."""
from __future__ import annotations

import dataclasses
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from semantic_forge.app_settings import AppSettings
from semantic_forge.db import Database
from semantic_forge.security.identity import Authenticator
from semantic_forge.security.secrets import SecretStore
from semantic_forge.services.audit import AuditLog
from semantic_forge.services.config_service import ConfigService
from semantic_forge.services.helios_runtime import HeliosRuntime
from semantic_forge.services.jobs import JobRunner
from semantic_forge.services.roles import RoleService

log = logging.getLogger(__name__)

# Process-wide hooks (an injected LLM client or document transport). Set on any view, seen by every workspace.
_HOOKS = frozenset({"llm_factory", "doc_transport"})


@dataclass
class Services:
    app: AppSettings
    db: Database
    secrets: SecretStore
    config: ConfigService
    audit: AuditLog
    roles: RoleService
    auth: Authenticator
    helios: HeliosRuntime
    jobs: JobRunner
    # Workspace view. Identity, roles, settings, secrets and the audit trail are shared by every
    # workspace; the content database, the Helios registry, jobs and files belong to one.
    workspace: str = "live"
    home: Path | None = None
    workspaces: dict[str, Any] = field(default_factory=dict)
    hooks: dict[str, Any] = field(default_factory=dict)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _HOOKS:
            self.hooks[name] = value
        else:
            object.__setattr__(self, name, value)

    def __getattr__(self, name: str) -> Any:            # only reached when normal lookup fails
        if name in _HOOKS:
            return self.__dict__.get("hooks", {}).get(name)
        raise AttributeError(name)

    @property
    def data_home(self) -> Path:
        """Where this workspace keeps its files (documents index and so on)."""
        return self.home or self.app.data_dir

    @property
    def shared_db(self) -> Database:
        """The database holding settings, secrets, roles and the audit trail."""
        return self.config.db

    def view(self, name: str) -> Services:
        return self.workspaces[name]

    def reload_all(self) -> None:
        """Settings are shared: after a change, every workspace's Helios rebuilds from them."""
        for v in (self.workspaces or {"self": self}).values():
            v.helios.reload()

    @classmethod
    def build(cls, app: AppSettings) -> Services:
        from semantic_forge.migrations import upgrade
        app.data_dir.mkdir(parents=True, exist_ok=True)
        app.helios_dir.mkdir(parents=True, exist_ok=True)
        app.demo_dir.mkdir(parents=True, exist_ok=True)
        upgrade(app.db_url)
        db = Database(app.db_url)
        secrets = SecretStore(app, db)
        config = ConfigService(app, db, secrets)
        audit = AuditLog(db)
        helios = HeliosRuntime(app, config, audit)
        jobs = JobRunner(db)
        interrupted = jobs.recover()
        if interrupted:
            log.warning("%s job(s) were interrupted by the last restart", interrupted)
        helios.reload()
        svc = cls(app, db, secrets, config, audit, RoleService(app, db), Authenticator(app), helios, jobs, "live", app.data_dir)
        demo = svc._build_demo()
        svc.workspaces.update(live=svc, demo=demo)          # one dict, shared by both views
        from semantic_forge.services.workspaces import migrate_demo_out_of_live
        try:
            migrate_demo_out_of_live(svc)
        except Exception:  # noqa: BLE001 - a failed move leaves both workspaces usable; it retries next start
            log.exception("moving demo content to the Demo workspace failed")
        for view in (svc, demo):
            try:
                from semantic_forge.services.governance import GovernanceService
                GovernanceService(view).prune("startup")       # audit, trace and check retention
            except Exception:  # noqa: BLE001 - retention must never block startup
                log.exception("retention pruning failed in %s", view.workspace)
        return svc

    def _build_demo(self) -> Services:
        """The Demo workspace: synthetic packs in their own content database and Helios registry."""
        from semantic_forge.migrations import upgrade
        home = self.app.data_dir / "workspaces" / "demo"
        (home / "helios").mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{(home / 'app.db').resolve()}"
        upgrade(url)
        db = Database(url)
        audit = self.audit.for_workspace("demo")
        helios = HeliosRuntime(self.app, self.config, audit, workspace="demo", helios_dir=home / "helios")
        jobs = JobRunner(db)
        jobs.recover()
        from semantic_forge.demo import packs
        packs.restore(demo_dir=self.app.demo_dir, runtime=helios, config=self.config)
        helios.reload()
        return dataclasses.replace(self, db=db, audit=audit, helios=helios, jobs=jobs, workspace="demo", home=home)
