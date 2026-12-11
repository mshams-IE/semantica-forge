"""The application's services, built once at startup."""
from __future__ import annotations

import logging
from dataclasses import dataclass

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
        from semantic_forge.demo import packs
        packs.restore(demo_dir=app.demo_dir, runtime=helios, config=config)
        helios.reload()
        svc = cls(app, db, secrets, config, audit, RoleService(app, db), Authenticator(app), helios, jobs)
        try:
            from semantic_forge.services.governance import GovernanceService
            GovernanceService(svc).prune("startup")       # audit, trace and check retention
        except Exception:  # noqa: BLE001 - retention must never block startup
            log.exception("retention pruning failed")
        return svc
