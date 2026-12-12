"""The embedded Helios: one place that builds Helios's objects from the effective settings
and rebuilds them, safely, when an administrator changes the configuration.

Everything Semantic Forge does with Helios goes through this adapter, so a change in a
Helios release touches one module. Helios is used as a library: no Helios server.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from dataclasses import dataclass
from typing import Any

from semantic_forge.app_settings import AppSettings
from semantic_forge.security.identity import Identity
from semantic_forge.services.audit import AuditLog, HeliosAuditSink
from semantic_forge.services.config_service import ConfigError, ConfigService, EffectiveConfig

log = logging.getLogger(__name__)


class DemoDataAuthorizer:
    """Platform authorizer for the synthetic demo packs only.

    Helios's default (EngineIdentityAuthorizer) refuses service-identity connections,
    because the warehouse cannot enforce the caller's permissions. DuckDB demo packs have
    no warehouse identity at all, so in demo mode, and only for connections registered by
    a demo pack, queries are allowed and the reason says so. Every other connection keeps
    Helios's fail-closed rule.
    """

    def __init__(self, demo_connections: set[str], fallback: Any):
        self.demo_connections, self.fallback = demo_connections, fallback

    def can_access(self, caller, resource, action):
        from helios_cortex.data_authorization import PlatformDataDecision
        if self._demo_resource(resource):
            return PlatformDataDecision(True, True, "demo pack: synthetic data in DuckDB, no warehouse identity")
        return self.fallback.can_access(caller, resource, action)

    def _demo_resource(self, resource) -> bool:
        # Only data sources a demo pack registered (their id is the pack's connection name).
        return resource.data_source_id in self.demo_connections


@dataclass
class HeliosHandles:
    config: EffectiveConfig
    stores: Any          # helios_serve.Stores
    generation: int


class HeliosRuntime:
    def __init__(self, app: AppSettings, config: ConfigService, audit: AuditLog, *, workspace: str = "live", helios_dir: Path | None = None):
        self.app, self.config, self.audit = app, config, audit
        self.workspace, self.helios_dir = workspace, helios_dir or app.helios_dir
        self._lock = threading.RLock()
        self._handles: HeliosHandles | None = None
        self._generation = 0
        self.last_error: str | None = None
        self.demo_connections: set[str] = set()

    # ------------------------------------------------------------------ lifecycle
    def reload(self) -> HeliosHandles | None:
        """Rebuild settings and stores. On error keep the previous working handles, so a
        bad change cannot take the running application down."""
        from helios_cortex.data_authorization import DataPolicy, EngineIdentityAuthorizer
        from helios_serve import Stores
        with self._lock:
            try:
                eff = self.config.build(workspace=self.workspace, helios_dir=self.helios_dir)
                platform = EngineIdentityAuthorizer()
                if self.workspace == "demo":     # synthetic DuckDB packs only; live keeps Helios's fail-closed rule
                    platform = DemoDataAuthorizer(self.demo_connections, platform)
                stores = Stores.from_settings(eff.settings, data_policy=DataPolicy(platform=platform),
                                              audit=HeliosAuditSink(self.audit))
                self._generation += 1
                self._handles = HeliosHandles(eff, stores, self._generation)
                self.last_error = None
                log.info("Helios runtime ready (generation %s)", self._generation)
            except ConfigError as exc:
                self.last_error = str(exc)
                log.error("Helios configuration rejected: %s", exc)
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.exception("Helios runtime failed to build")
            return self._handles

    @property
    def handles(self) -> HeliosHandles:
        with self._lock:
            if self._handles is None:
                self.reload()
            if self._handles is None:
                raise RuntimeError(self.last_error or "Helios is not configured")
            return self._handles

    @property
    def settings(self):
        return self.handles.config.settings

    @property
    def stores(self):
        return self.handles.stores

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def caller(identity: Identity):
        from helios_cortex import Caller
        return Caller(identity.username, token=identity.token)

    def engine(self, connection: str | None = None):
        return self.stores.engines(connection)

    def registry(self):
        return self.stores.registry

    def facade(self, identity: Identity | None = None):
        from helios_semantic import Helios
        return Helios(self.stores, caller=self.caller(identity) if identity else None)

    def health(self) -> dict[str, Any]:
        from helios_serve import health
        try:
            return health(self.stores)
        except Exception as exc:  # noqa: BLE001
            return {"status": "unavailable", "components": [], "error": self.last_error or str(exc)}

