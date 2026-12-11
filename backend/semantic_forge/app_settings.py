"""Semantic Forge's own process settings (SF_* environment variables).

These are deployment settings that an administrator sets on the AMP project, not in
the UI: where state lives, which mode the application runs in, how people sign in,
and the key that encrypts UI-managed secrets. Helios's settings are managed separately
by :mod:`semantic_forge.services.config_service`.
"""
from __future__ import annotations

import os
from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Mode(str, Enum):
    DEMO = "demo"              # DuckDB demo packs, local sign-in allowed, no enterprise guarantees
    ENTERPRISE = "enterprise"  # fail closed: verified identity and an external secret key are required


class AuthMode(str, Enum):
    LOCAL = "local"            # one configured local user; refused in enterprise mode
    PROXY_HEADER = "proxy_header"  # a trusted reverse proxy (e.g. Workbench) supplies the user in a header
    JWT = "jwt"                # a bearer JWT verified against the identity provider's JWKS


class AppSettings(BaseSettings):
    # env_ignore_empty: a variable left blank in Workbench (exported as "") means "use the default", not an invalid value
    model_config = SettingsConfigDict(env_prefix="SF_", extra="ignore", frozen=True, env_ignore_empty=True)

    mode: Mode = Mode.DEMO
    data_dir: Path = Field(default_factory=lambda: Path(os.environ.get("CDSW_PROJECT_DIR", ".")) / "semantic-forge-data")
    database_url: SecretStr | None = None  # default: sqlite:///<data_dir>/app.db
    secret_key: SecretStr | None = None    # Fernet key; externally managed. Required in enterprise mode.

    auth_mode: AuthMode = AuthMode.LOCAL
    local_user: str = "demo-admin"
    trusted_user_header: str | None = None    # e.g. Remote-User; only with auth_mode=proxy_header
    trusted_proxy_secret: SecretStr | None = None  # optional shared secret the proxy must send in X-SF-Proxy-Secret
    jwt_jwks_url: str | None = None
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwt_username_claim: str = "preferred_username"

    admin_users: str = ""      # comma-separated usernames that are always administrators
    host: str = "127.0.0.1"
    port: int = Field(default_factory=lambda: int(os.environ.get("CDSW_APP_PORT") or os.environ.get("CDSW_READONLY_PORT") or 8100))
    static_dir: Path | None = None
    log_level: str = "INFO"
    query_row_limit: int = 1000
    query_timeout_seconds: int = 120

    @field_validator("log_level")
    @classmethod
    def _level(cls, v: str) -> str:
        return v.upper()

    @property
    def admins(self) -> set[str]:
        return {u.strip() for u in self.admin_users.split(",") if u.strip()}

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url.get_secret_value()
        return f"sqlite:///{(self.data_dir / 'app.db').resolve()}"

    @property
    def helios_dir(self) -> Path:
        return self.data_dir / "helios"

    @property
    def demo_dir(self) -> Path:
        return self.data_dir / "demo"

    def problems(self) -> list[str]:
        """Deployment errors that must stop an enterprise-mode start (fail closed)."""
        out: list[str] = []
        if self.mode is Mode.ENTERPRISE:
            if self.auth_mode is AuthMode.LOCAL:
                out.append("SF_AUTH_MODE=local is not allowed in enterprise mode; use proxy_header or jwt")
            if self.auth_mode is AuthMode.PROXY_HEADER and not self.trusted_user_header:
                out.append("SF_AUTH_MODE=proxy_header needs SF_TRUSTED_USER_HEADER")
            if self.auth_mode is AuthMode.JWT and not self.jwt_jwks_url:
                out.append("SF_AUTH_MODE=jwt needs SF_JWT_JWKS_URL")
            if not self.secret_key:
                out.append("SF_SECRET_KEY (an externally managed Fernet key) is required in enterprise mode")
            if not self.admins:
                out.append("SF_ADMIN_USERS must name at least one administrator in enterprise mode")
        return out


@lru_cache
def get_app_settings() -> AppSettings:
    return AppSettings()
