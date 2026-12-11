"""Semantic Forge's own process settings (SF_* environment variables).

These are deployment settings that an administrator sets on the AMP project, not in
the UI: where state lives, which mode the application runs in, how people sign in,
and the key that encrypts UI-managed secrets. Helios's settings are managed separately
by :mod:`semantic_forge.services.config_service`.
"""
from __future__ import annotations

import json
import os
from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Mode(str, Enum):
    DEMO = "demo"              # DuckDB demo packs, local sign-in allowed, no enterprise guarantees
    ENTERPRISE = "enterprise"  # fail closed: verified identity and an external secret key are required


WORKBENCH_USER_HEADER = "Remote-User"        # injected by the Cloudera AI Workbench application proxy
WORKBENCH_PERM_HEADER = "Remote-User-Perm"   # RO, RW or Unauthorized (the user's permission on the project)


def on_workbench() -> bool:
    return bool(os.environ.get("CDSW_PROJECT_ID") or os.environ.get("CDSW_APP_PORT"))


DEPLOYER_FILE = ".deployer.json"
MIN_PASSPHRASE = 16


def fernet_key(value: str) -> tuple[bytes, str]:
    """(Fernet key, kind) for SF_SECRET_KEY. A generated Fernet key is used as is. Any other value
    of at least 16 characters is treated as a passphrase and stretched with scrypt, so people can
    paste a long random string or a password-manager secret. Shorter values raise ValueError."""
    import base64
    import hashlib
    v = value.strip()
    try:
        raw = base64.urlsafe_b64decode(v.encode())
        if len(v) == 44 and len(raw) == 32:
            return v.encode(), "fernet"
    except ValueError:
        pass
    if len(v) < MIN_PASSPHRASE:
        raise ValueError(f"SF_SECRET_KEY is too short ({len(v)} characters). Use a generated key "
                         "(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())') "
                         f"or a passphrase of at least {MIN_PASSPHRASE} characters, or leave it blank in demo mode.")
    derived = hashlib.scrypt(v.encode(), salt=b"semantic-forge/secret-key/v1", n=2**14, r=8, p=1, dklen=32)
    return base64.urlsafe_b64encode(derived), "passphrase"


def workbench_user_candidates() -> list[str]:
    """Who is running this Workbench engine: the project owner (PROJECT_OWNER, a user or a team)
    and the workload user (HADOOP_USER_NAME). Set by the platform, never by a browser."""
    names = [os.environ.get("PROJECT_OWNER", ""), os.environ.get("HADOOP_USER_NAME", "")]
    return list(dict.fromkeys(n.strip() for n in names if n and n.strip()))


def record_deployer(data_dir: Path) -> list[str]:
    """Called by the AMP setup job, which runs as the person who deployed the AMP. Written once:
    later setup runs (or someone else re-running the job) never change who the deployer is."""
    f = data_dir / DEPLOYER_FILE
    if f.exists():
        return json.loads(f.read_text()).get("users", [])
    users = workbench_user_candidates()
    if users:
        data_dir.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"users": users, "source": {k: os.environ.get(k) for k in ("PROJECT_OWNER", "HADOOP_USER_NAME")},
                                 "project": os.environ.get("CDSW_PROJECT")}, indent=1))
    return users


class AuthMode(str, Enum):
    WORKBENCH = "workbench"    # Cloudera AI Workbench application proxy: Remote-User / Remote-User-Perm (default on Workbench)
    LOCAL = "local"            # one configured local user (local development); refused in enterprise mode
    PROXY_HEADER = "proxy_header"  # a trusted reverse proxy (e.g. Workbench) supplies the user in a header
    JWT = "jwt"                # a bearer JWT verified against the identity provider's JWKS


class AppSettings(BaseSettings):
    # env_ignore_empty: a variable left blank in Workbench (exported as "") means "use the default", not an invalid value
    model_config = SettingsConfigDict(env_prefix="SF_", extra="ignore", frozen=True, env_ignore_empty=True)

    mode: Mode = Mode.DEMO
    data_dir: Path = Field(default_factory=lambda: Path(os.environ.get("CDSW_PROJECT_DIR", ".")) / "semantic-forge-data")
    database_url: SecretStr | None = None  # default: sqlite:///<data_dir>/app.db
    secret_key: SecretStr | None = None    # Fernet key; externally managed. Required in enterprise mode.

    # Default: the Workbench proxy's identity when running on Workbench, otherwise one local user.
    auth_mode: AuthMode = Field(default_factory=lambda: AuthMode.WORKBENCH if on_workbench() else AuthMode.LOCAL)
    local_user: str = ""      # default: the user who deployed the AMP, else "demo-admin"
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
    def user_header(self) -> str | None:
        """The header a trusted proxy puts the signed-in user in, for header-based modes."""
        if self.auth_mode is AuthMode.WORKBENCH:
            return WORKBENCH_USER_HEADER
        if self.auth_mode is AuthMode.PROXY_HEADER:
            return self.trusted_user_header
        return None

    @property
    def deployers(self) -> list[str]:
        """The user who deployed the AMP (recorded by the setup job), else this engine's platform user."""
        try:
            users = json.loads((self.data_dir / DEPLOYER_FILE).read_text()).get("users", [])
        except (OSError, ValueError):
            users = []
        return users or workbench_user_candidates()

    @property
    def local_username(self) -> str:
        return self.local_user or next(iter(self.deployers), "") or "demo-admin"

    @property
    def admins(self) -> set[str]:
        """SF_ADMIN_USERS when set; otherwise the person who deployed the AMP."""
        named = {u.strip() for u in self.admin_users.split(",") if u.strip()}
        return named or set(self.deployers)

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
        """Deployment errors that must stop a start: any invalid secret key, and enterprise fail-closed rules."""
        out: list[str] = []
        if self.secret_key and self.mode is Mode.ENTERPRISE:
            # demo mode falls back to the installation's generated key instead (see SecretStore)
            try:
                fernet_key(self.secret_key.get_secret_value())
            except ValueError as exc:
                out.append(str(exc))
        if self.mode is Mode.ENTERPRISE:
            if self.auth_mode is AuthMode.LOCAL:
                out.append("SF_AUTH_MODE=local is not allowed in enterprise mode; use workbench (default on Workbench), proxy_header or jwt")
            if self.auth_mode is AuthMode.PROXY_HEADER and not self.trusted_user_header:
                out.append("SF_AUTH_MODE=proxy_header needs SF_TRUSTED_USER_HEADER")
            if self.auth_mode is AuthMode.JWT and not self.jwt_jwks_url:
                out.append("SF_AUTH_MODE=jwt needs SF_JWT_JWKS_URL")
            if not self.secret_key:
                out.append("SF_SECRET_KEY (an externally managed key or passphrase) is required in enterprise mode")
            if not self.admins and self.auth_mode is not AuthMode.WORKBENCH:
                # On Workbench the deployer (or, failing that, the first project editor to sign in) is administrator.
                out.append("SF_ADMIN_USERS must name at least one administrator in enterprise mode")
        return out


@lru_cache
def get_app_settings() -> AppSettings:
    return AppSettings()
