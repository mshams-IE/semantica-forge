"""One authoritative configuration mechanism for Helios, with documented precedence.

Precedence, highest first (the same order Helios itself applies, with the UI slotted
below everything the platform manages):

1. Environment variables: ``HELIOS_*`` (``HELIOS_LLM__MODEL``), Helios's conventional
   names (``LLM_PROVIDER``, ``ANTHROPIC_API_KEY``...), and, with ``HELIOS_PROFILE=workbench``,
   the Workbench names (``IMPALA_*``, ``WORKLOAD_*``, ``ATLAS_*``, ``INFERENCE_*``).
2. A ``helios.toml`` named by ``HELIOS_CONFIG``.
3. Values an administrator saves in Semantic Forge (non-secret values in the app
   database; secrets encrypted with SF_SECRET_KEY).
4. Helios's defaults.

A value set by 1 or 2 is *managed*: the UI shows its source and refuses to change it.
The result is always a real ``helios_cortex.settings.Settings`` (or the Workbench
subclass), validated by Helios, so nothing here re-implements Helios's settings.
"""
from __future__ import annotations

import copy
import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import SecretStr, ValidationError
from pydantic_settings import EnvSettingsSource, InitSettingsSource
from sqlalchemy import select

from semantic_forge.app_settings import AppSettings
from semantic_forge.db import ConfigEntry, Database, utcnow
from semantic_forge.security.secrets import SecretStore, SecretsUnavailable

log = logging.getLogger(__name__)

Kind = Literal["text", "url", "int", "float", "bool", "enum", "secret", "path", "list"]


@dataclass(frozen=True)
class FieldSpec:
    key: str                      # dotted path; Helios settings path unless it starts with "policy." or "app."
    section: str
    label: str
    kind: Kind = "text"
    options: tuple[str, ...] = ()
    help: str = ""
    default: Any = None
    restart: bool = False         # needs a controlled restart (process-level, e.g. TLS trust)
    placeholder: str = ""
    minimum: float | None = None
    maximum: float | None = None

    @property
    def helios(self) -> bool:
        return not self.key.startswith(("policy.", "app."))

    @property
    def secret(self) -> bool:
        return self.kind == "secret"


SECTIONS: list[dict[str, str]] = [
    {"id": "llm", "label": "LLM and AI inference", "description": "The OpenAI-compatible endpoint Helios uses to propose semantic models. Published models and governed queries keep working without it."},
    {"id": "impala", "label": "Impala", "description": "The enterprise SQL engine. Queries run as the signed-in user through impersonation or the caller's token; Ranger enforces access."},
    {"id": "atlas", "label": "Apache Atlas", "description": "Business glossary, metadata and lineage. Optional: discovery degrades gracefully without it."},
    {"id": "storage", "label": "Registry and storage", "description": "Where Helios keeps its model registry and published Ossie artifacts."},
    {"id": "security", "label": "TLS and trust", "description": "Enterprise certificate authorities for outbound TLS."},
    {"id": "documents", "label": "Document intelligence", "description": "Where document search comes from. Results are filtered by access control and identifiers are verified against the warehouse as the signed-in user."},
    {"id": "governance", "label": "Discovery and governance policies", "description": "Limits and approval rules Semantic Forge enforces."},
]

FIELDS: list[FieldSpec] = [
    # LLM
    FieldSpec("llm.provider", "llm", "Provider", "enum", ("openai", "anthropic", "mistral"),
              "Use openai for any OpenAI-compatible endpoint, including Cloudera AI Inference and local Qwen models."),
    FieldSpec("llm.base_url", "llm", "Endpoint URL", "url", placeholder="https://<ai-inference-host>/namespaces/serving-default/endpoints/<name>/v1"),
    FieldSpec("llm.model", "llm", "Model name", placeholder="e.g. meta/llama-3.3-70b-instruct or Qwen/Qwen3-32B"),
    FieldSpec("llm.api_key", "llm", "API token", "secret", help="Stored encrypted; never returned to the browser."),
    FieldSpec("llm.timeout_seconds", "llm", "Request timeout (s)", "float", default=30.0, minimum=1, maximum=900),
    FieldSpec("llm.max_tokens", "llm", "Maximum tokens", "int", default=16000, minimum=256, maximum=200000),
    FieldSpec("llm.reasoning_effort", "llm", "Reasoning effort", "enum", ("", "low", "medium", "high"),
              "Only for reasoning models that accept it."),
    # Impala
    FieldSpec("connections.default.engine", "impala", "Engine", "enum", ("impala", "duckdb", "trino", "sqlalchemy"),
              "impala for Cloudera Data Warehouse. Demo packs add their own DuckDB connections."),
    FieldSpec("connections.default.host", "impala", "Host or JDBC URL", placeholder="jdbc:impala://<vw-host>:443/default;transportMode=http;httpPath=cliservice"),
    FieldSpec("connections.default.port", "impala", "Port", "int", minimum=1, maximum=65535),
    FieldSpec("connections.default.http_path", "impala", "HTTP path", placeholder="cliservice"),
    FieldSpec("connections.default.database", "impala", "Default database", default="default"),
    FieldSpec("connections.default.identity", "impala", "Caller identity", "enum", ("impersonate", "token", "service"), default="impersonate",
              help=
              "impersonate runs every query as the signed-in user (doAs) and verifies EFFECTIVE_USER(). service runs as the workload user and is refused in enterprise mode for user queries."),
    FieldSpec("connections.default.user", "impala", "Workload user"),
    FieldSpec("connections.default.password", "impala", "Workload password", "secret"),
    # Atlas
    FieldSpec("catalogs.default.catalog", "atlas", "Catalog type", "enum", ("atlas",), default=None),
    FieldSpec("catalogs.default.base_url", "atlas", "Atlas API URL", "url", placeholder="https://<datalake-host>/<datalake>/cdp-proxy-api/atlas/api/atlas/v2"),
    FieldSpec("catalogs.default.user", "atlas", "User"),
    FieldSpec("catalogs.default.password", "atlas", "Password", "secret"),
    FieldSpec("catalogs.default.verify_ssl", "atlas", "Verify TLS", "bool", default=True),
    # Storage
    FieldSpec("registry_url", "storage", "Registry database URL", "secret", restart=True,
              help="Empty means the embedded SQLite registry. A PostgreSQL URL for shared deployments (run the registry upgrade first)."),
    FieldSpec("artifact_storage.location", "storage", "Artifact location", restart=True,
              placeholder="s3://bucket/helios — empty means local storage in the project"),
    # Security
    FieldSpec("app.tls.ca_bundle", "security", "Enterprise CA bundle (PEM)", "path", restart=True,
              help="A PEM file in the project. The launcher exports it as SSL_CERT_FILE and REQUESTS_CA_BUNDLE, so it applies after a restart."),
    # Governance policies (Semantic Forge's own)
    FieldSpec("policy.discovery.max_tables", "governance", "Max tables per discovery run", "int", default=50, minimum=1, maximum=2000),
    FieldSpec("policy.discovery.max_profile_rows", "governance", "Max rows per table to profile", "int", default=50_000_000, minimum=1000, maximum=10_000_000_000,
              help="Helios profiles whole tables (it does not sample in 0.3.0). Larger tables are held back until a modeler excludes them or explicitly allows the scan; point discovery at a curated view instead."),
    FieldSpec("policy.discovery.max_overlap_checks", "governance", "Max key-overlap checks per run", "int", default=150, minimum=10, maximum=5000,
              help="Bounds the key scout, which verifies relationships Helios's name rules miss (SAP-style column names)."),
    FieldSpec("policy.review.auto_accept_threshold", "governance", "Bulk-accept confidence threshold", "float", default=0.9, minimum=0.5, maximum=1.0,
              help="Confidence is evidence, not proof: critical metrics and ambiguous joins always need an explicit decision."),
    FieldSpec("policy.review.explicit_sections", "governance", "Always require explicit approval for", "list",
              default=["metrics", "relationships:ambiguous", "classifications:sensitive"]),
    FieldSpec("policy.review.separation_of_duties", "governance", "Publisher must differ from editor", "bool", default=False),
    FieldSpec("policy.query.row_limit", "governance", "Query row limit", "int", default=1000, minimum=1, maximum=100000),
    FieldSpec("policy.query.timeout_seconds", "governance", "Query timeout (s)", "int", default=120, minimum=5, maximum=3600),
    FieldSpec("app.documents.adapter", "documents", "Document source", "enum", ("off", "builtin", "http"), default="off",
              help="builtin: the local full-text index (demo packs and uploads). http: your enterprise search endpoint."),
    FieldSpec("app.documents.http_url", "documents", "Search endpoint URL", "url", placeholder="https://search.example.com/api/semantic-forge/search",
              help="POST {query, user, limit} → {results: [{id, title, snippet, url, acl}]}. The verified user is sent so the endpoint can enforce its own ACLs."),
    FieldSpec("app.documents.http_token", "documents", "Search endpoint token", "secret", help="Stored encrypted; never returned to the browser."),
    FieldSpec("app.documents.verify_identifiers", "documents", "Verify identifiers against the warehouse", "bool", default=True),
    FieldSpec("policy.workspace.demo_access", "governance", "Who can open the Demo workspace", "enum",
              options=("presenters", "everyone", "off"), default="presenters",
              help="presenters: administrators and people with the Demo presenter role. everyone: any signed-in user. "
                   "off: hidden. The Demo workspace holds synthetic data only and never sees live connections."),
    FieldSpec("policy.mcp.enabled", "governance", "Agent (MCP) endpoint enabled", "bool", default=True),
    FieldSpec("policy.mcp.token_max_days", "governance", "Agent token maximum lifetime (days)", "int", default=90, minimum=1, maximum=365),
    FieldSpec("policy.mcp.rate_per_minute", "governance", "Agent calls per token per minute", "int", default=120, minimum=1, maximum=10000),
    FieldSpec("policy.mcp.allow_query", "governance", "Agents may run queries (not only read metadata)", "bool", default=True),
    FieldSpec("policy.audit.retention_days", "governance", "Audit retention (days)", "int", default=365, minimum=7, maximum=3650),
]
SPECS = {f.key: f for f in FIELDS}


# ----------------------------------------------------------------------------- helpers
def _set(d: dict, dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    for p in parts[:-1]:
        d = d.setdefault(p, {})
    d[parts[-1]] = value


def _get(d: dict, dotted: str) -> Any:
    for p in dotted.split("."):
        if not isinstance(d, dict) or p not in d:
            return None
        d = d[p]
    return d


def _flatten(d: dict, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and v:
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _plain(v: Any) -> Any:
    if isinstance(v, SecretStr):
        return v.get_secret_value()
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


def settings_class() -> type:
    """Helios's Settings, or the profile named by HELIOS_PROFILE (``workbench``)."""
    from helios_cortex.settings import Settings
    name = os.environ.get("HELIOS_PROFILE")
    if not name:
        return Settings
    from helios_cortex import plugins
    cls = plugins.load(plugins.PROFILES, name)
    if not (isinstance(cls, type) and issubclass(cls, Settings)):
        raise RuntimeError(f"HELIOS_PROFILE={name!r} is not a Helios settings profile")
    return cls


def managed_values(cls: type | None = None) -> tuple[dict, dict[str, str]]:
    """Values the platform manages (env, profile, config file) and where each came from."""
    cls = cls or settings_class()
    init = InitSettingsSource(cls, init_kwargs={})
    env = EnvSettingsSource(cls, env_prefix="HELIOS_", env_nested_delimiter="__")
    sources = cls.settings_customise_sources(cls, init, env, init, init)[1:]  # drop init: that is ours
    merged: dict = {}
    origin: dict[str, str] = {}
    for src in reversed(sources):  # lowest priority first
        name = type(src).__name__
        label = {"EnvSettingsSource": "environment (HELIOS_*)", "ConventionalEnvironment": "environment",
                 "WorkbenchEnvironment": "Workbench environment", "InitSettingsSource": "helios.toml"}.get(name, name)
        try:
            values = _plain(src())
        except Exception as exc:  # noqa: BLE001 - a broken file or variable is reported, not fatal here
            log.warning("settings source %s failed: %s", name, exc)
            continue
        for k in _flatten(values):
            origin[k] = label
        merged = _merge(merged, values)
    return merged, origin


class ConfigError(ValueError):
    pass


def validate_plugins(settings: Any) -> None:
    """Run the Cloudera plugins' option validation (Helios validates these lazily, when an
    engine or catalog is first built), so a bad value is refused at save time."""
    for name, conn in settings.connections.items():
        if conn.engine == "impala":
            try:
                from helios_cloudera.impala import impala_config_for
                impala_config_for(conn)
            except ImportError:
                raise ConfigError("the Impala engine needs helios-cloudera") from None
            except (ValueError, ValidationError) as exc:
                raise ConfigError(f"Impala connection {name!r}: {_short(exc)}") from None
    cat = settings.catalog()
    if cat is not None and cat.catalog == "atlas":
        try:
            from helios_cloudera.atlas import atlas_config_for
            atlas_config_for(cat)
        except (ValueError, ValidationError) as exc:
            raise ConfigError(f"Atlas catalog: {_short(exc)}") from None


def _short(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'value'}: {e['msg']}" for e in exc.errors())
    return str(exc)


@dataclass
class EffectiveConfig:
    settings: Any                      # helios Settings
    managed: dict
    origin: dict[str, str]
    ui: dict
    problems: list[str] = field(default_factory=list)


class ConfigService:
    def __init__(self, app: AppSettings, db: Database, secrets: SecretStore):
        self.app, self.db, self.secrets = app, db, secrets
        self._lock = threading.RLock()
        self._extra_connections: dict[str, dict] = {}   # demo packs register their DuckDB connections here

    # ------------------------------------------------------------------ stored UI values
    def ui_values(self) -> dict[str, Any]:
        with self.db.session() as s:
            return {e.key: e.value for e in s.scalars(select(ConfigEntry))}

    def policy(self, key: str) -> Any:
        spec = SPECS[key]
        value = self.ui_values().get(key)
        return spec.default if value in (None, "") else value

    def register_connection(self, name: str, options: dict) -> None:
        with self._lock:
            self._extra_connections[name] = options

    def unregister_connection(self, name: str) -> None:
        with self._lock:
            self._extra_connections.pop(name, None)

    # ------------------------------------------------------------------ build Helios settings
    def build(self, overrides: dict[str, Any] | None = None, secret_overrides: dict[str, str] | None = None, *,
              workspace: str = "live", helios_dir: Path | None = None) -> EffectiveConfig:
        """The effective Helios Settings for a workspace. ``overrides`` let a test run on unsaved values.

        Live sees the configured estate and never the demo packs. Demo sees only the demo packs' DuckDB
        connections, in its own registry and artifact folder; it shares only the LLM and evidence settings,
        never a warehouse connection, catalog or registry of the live estate."""
        cls = settings_class()
        managed, origin = managed_values(cls)
        flat_ui = {**self.ui_values(), **(overrides or {})}
        demo = workspace == "demo"
        if demo:
            isolated = ("connections", "catalogs", "registry_url", "artifact_storage", "artifacts_dir", "runs_dir")
            flat_ui = {k: v for k, v in flat_ui.items() if k.split(".")[0] not in isolated}
            managed = {k: v for k, v in managed.items() if k not in isolated}
        nested: dict = {"data_dir": str(helios_dir or self.app.helios_dir)}
        for key, value in flat_ui.items():
            spec = SPECS.get(key)
            if spec and spec.helios and value not in (None, "") and not spec.secret:
                _set(nested, key, value)
        for spec in FIELDS:
            if spec.secret and spec.helios and not (demo and spec.key.split(".")[0] in isolated):
                value = (secret_overrides or {}).get(spec.key)
                if value is None:
                    try:
                        value = self.secrets.get(spec.key)
                    except SecretsUnavailable:
                        value = None
                if value:
                    _set(nested, spec.key, value)
        # A section left half-configured in the UI is dropped rather than failing the whole app.
        problems: list[str] = []
        conn = _get(nested, "connections.default")
        if isinstance(conn, dict) and not _get(managed, "connections.default") and not conn.get("host") and conn.get("engine") != "duckdb":
            nested["connections"].pop("default")
        cat = _get(nested, "catalogs.default")
        if isinstance(cat, dict) and not _get(managed, "catalogs.default") and not cat.get("base_url"):
            nested["catalogs"].pop("default")
        if _get(nested, "llm") and not _get(nested, "llm.provider") and not _get(managed, "llm.provider"):
            nested.pop("llm")
        # Safe default for the warehouse identity: run as the signed-in user unless an admin chose otherwise.
        if (_get(nested, "connections.default") or _get(managed, "connections.default")) and \
                not _get(nested, "connections.default.identity") and not _get(managed, "connections.default.identity"):
            _set(nested, "connections.default.identity", "impersonate")
        if demo:
            for name, opts in self._extra_connections.items():
                _set(nested, f"connections.{name}", opts)
        effective = _merge(nested, managed)
        try:
            settings = cls(**effective)
        except ValidationError as exc:
            msgs = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
            raise ConfigError(f"Helios rejected the configuration: {msgs}") from None
        return EffectiveConfig(settings, managed, origin, flat_ui, problems)

    # ------------------------------------------------------------------ views for the UI
    def view(self) -> dict[str, Any]:
        cls = settings_class()
        managed, origin = managed_values(cls)
        ui = self.ui_values()
        secret_state = self.secrets.describe()
        out = []
        for spec in FIELDS:
            is_managed = spec.helios and _get(managed, spec.key) is not None
            entry: dict[str, Any] = {
                "key": spec.key, "section": spec.section, "label": spec.label, "kind": spec.kind,
                "options": list(spec.options), "help": spec.help, "placeholder": spec.placeholder,
                "restart": spec.restart, "min": spec.minimum, "max": spec.maximum,
                "locked": is_managed, "source": origin.get(spec.key) if is_managed else ("ui" if spec.key in ui or spec.key in secret_state else "default"),
            }
            if spec.secret:
                entry["value"] = None
                entry["set"] = bool(is_managed or spec.key in secret_state)
                entry["fingerprint"] = secret_state.get(spec.key, {}).get("fingerprint") if not is_managed else None
            else:
                v = _get(managed, spec.key) if is_managed else ui.get(spec.key, spec.default)
                entry["value"] = v
            out.append(entry)
        return {"sections": SECTIONS, "fields": out, "profile": os.environ.get("HELIOS_PROFILE"),
                "precedence": ["environment", "helios.toml (HELIOS_CONFIG)", "Semantic Forge UI", "Helios defaults"],
                "secrets_available": self.secrets.available, "secret_key_source": self.secrets.key_source}

    # ------------------------------------------------------------------ updates
    def validate_values(self, values: dict[str, Any]) -> dict[str, Any]:
        cls = settings_class()
        managed, origin = managed_values(cls)
        clean: dict[str, Any] = {}
        for key, value in values.items():
            spec = SPECS.get(key)
            if spec is None:
                raise ConfigError(f"unknown setting {key!r}")
            if spec.helios and _get(managed, key) is not None:
                raise ConfigError(f"{spec.label} is managed by the {origin.get(key, 'environment')} and cannot be changed here")
            clean[key] = self._coerce(spec, value)
        return clean

    @staticmethod
    def _coerce(spec: FieldSpec, value: Any) -> Any:
        if value in (None, ""):
            return None
        try:
            if spec.kind == "int":
                value = int(value)
            elif spec.kind == "float":
                value = float(value)
            elif spec.kind == "bool":
                value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
            elif spec.kind == "list":
                value = list(value) if isinstance(value, (list, tuple)) else [v.strip() for v in str(value).split(",") if v.strip()]
            else:
                value = str(value).strip()
        except (TypeError, ValueError):
            raise ConfigError(f"{spec.label}: expected {spec.kind}") from None
        if spec.kind in ("int", "float"):
            if spec.minimum is not None and value < spec.minimum or spec.maximum is not None and value > spec.maximum:
                raise ConfigError(f"{spec.label} must be between {spec.minimum} and {spec.maximum}")
        if spec.kind == "enum" and value not in spec.options:
            raise ConfigError(f"{spec.label} must be one of {', '.join(o for o in spec.options if o)}")
        if spec.kind == "url" and not str(value).lower().startswith(("https://", "http://")):
            raise ConfigError(f"{spec.label} must be an http(s) URL")
        if spec.kind == "path":
            p = Path(value)
            if not p.is_file():
                raise ConfigError(f"{spec.label}: no file at {value}")
        return value

    def save(self, values: dict[str, Any], secrets: dict[str, str | None], actor: str) -> list[str]:
        """Persist non-secret values and secrets; returns the keys that changed. Validates the
        resulting Helios settings first, so a bad value never reaches the running app."""
        clean = self.validate_values(values)
        for key in secrets:
            spec = SPECS.get(key)
            if not spec or not spec.secret:
                raise ConfigError(f"{key!r} is not a secret setting")
        managed, _ = managed_values()
        for key in secrets:
            if _get(managed, key) is not None:
                raise ConfigError(f"{SPECS[key].label} is managed by the environment and cannot be changed here")
        if any(v for v in secrets.values()) and not self.secrets.available:
            raise ConfigError("secret storage is disabled: the administrator must set SF_SECRET_KEY")
        # dry run with the proposed values, including the engine and catalog plugins' own checks
        current = self.ui_values()
        eff = self.build(overrides={**current, **clean}, secret_overrides={k: v for k, v in secrets.items() if v})
        validate_plugins(eff.settings)
        changed: list[str] = []
        with self._lock, self.db.session() as s:
            for key, value in clean.items():
                row = s.get(ConfigEntry, key)
                if value is None:
                    if row:
                        s.delete(row)
                        changed.append(key)
                    continue
                if row is None:
                    s.add(ConfigEntry(key=key, value=value, updated_by=actor, updated_at=utcnow()))
                    changed.append(key)
                elif row.value != value:
                    row.value, row.updated_by, row.updated_at = value, actor, utcnow()
                    changed.append(key)
        for key, value in secrets.items():
            if value is None or value == "":
                self.secrets.delete(key)
            else:
                self.secrets.put(key, value, actor)
            changed.append(key)
        return changed
