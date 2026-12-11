"""Configuration precedence, validation and secret handling."""
from __future__ import annotations

import pytest
from semantic_forge.app_settings import AppSettings
from semantic_forge.db import Database
from semantic_forge.migrations import upgrade
from semantic_forge.security.secrets import SecretStore
from semantic_forge.services.config_service import ConfigError, ConfigService


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("SF_DATA_DIR", str(tmp_path / "data"))
    app = AppSettings()
    app.data_dir.mkdir(parents=True)
    upgrade(app.db_url)
    db = Database(app.db_url)
    return ConfigService(app, db, SecretStore(app, db))


def test_ui_values_build_real_helios_settings(config):
    config.save({"llm.provider": "openai", "llm.base_url": "https://inference.example/v1", "llm.model": "qwen3"},
                {"llm.api_key": "sk-test-123456"}, "admin")
    s = config.build().settings
    assert s.llm.provider == "openai" and s.llm.model == "qwen3"
    assert s.llm.api_key.get_secret_value() == "sk-test-123456"


def test_secrets_never_appear_in_view(config):
    config.save({}, {"llm.api_key": "sk-very-secret-value"}, "admin")
    view = config.view()
    assert "sk-very-secret-value" not in repr(view)
    f = next(f for f in view["fields"] if f["key"] == "llm.api_key")
    assert f["set"] is True and f["value"] is None and f["fingerprint"]


def test_secret_is_encrypted_at_rest(config):
    config.save({}, {"llm.api_key": "sk-plaintext-check"}, "admin")
    from semantic_forge.db import SecretEntry
    with config.db.session() as s:
        row = s.get(SecretEntry, "llm.api_key")
        assert "sk-plaintext-check" not in row.ciphertext


def test_environment_wins_and_locks_the_field(config, monkeypatch):
    monkeypatch.setenv("HELIOS_LLM__MODEL", "env-model")
    monkeypatch.setenv("HELIOS_LLM__PROVIDER", "openai")
    view = {f["key"]: f for f in config.view()["fields"]}
    assert view["llm.model"]["locked"] and view["llm.model"]["value"] == "env-model"
    with pytest.raises(ConfigError, match="managed"):
        config.save({"llm.model": "ui-model"}, {}, "admin")


def test_workbench_variables_are_detected(config, monkeypatch):
    monkeypatch.setenv("HELIOS_PROFILE", "workbench")
    monkeypatch.setenv("INFERENCE_BASE_URL", "https://ai-inference.example/v1")
    monkeypatch.setenv("INFERENCE_MODEL", "meta/llama-3.3-70b-instruct")
    monkeypatch.setenv("INFERENCE_TOKEN", "jwt-abcdef123456")
    view = {f["key"]: f for f in config.view()["fields"]}
    assert view["llm.base_url"]["locked"] and view["llm.base_url"]["source"] == "Workbench environment"
    assert view["llm.api_key"]["set"] and view["llm.api_key"]["value"] is None
    s = config.build().settings
    assert s.llm.model == "meta/llama-3.3-70b-instruct"


def test_invalid_values_are_rejected_before_saving(config):
    with pytest.raises(ConfigError):
        config.save({"llm.timeout_seconds": -3}, {}, "admin")
    with pytest.raises(ConfigError):
        config.save({"llm.provider": "not-a-provider"}, {}, "admin")
    with pytest.raises(ConfigError):
        config.save({"llm.base_url": "ftp://x"}, {}, "admin")
    assert config.ui_values() == {}


def test_helios_validation_is_applied(config):
    # Impala in impersonate mode needs a workload user and password: Helios's own rule.
    with pytest.raises(ConfigError, match="Impala connection"):
        config.save({"connections.default.engine": "impala", "connections.default.host": "impala.example",
                     "connections.default.identity": "impersonate"}, {}, "admin")


def test_policies_have_defaults(config):
    assert config.policy("policy.review.auto_accept_threshold") == 0.9
    config.save({"policy.review.auto_accept_threshold": 0.95}, {}, "admin")
    assert config.policy("policy.review.auto_accept_threshold") == 0.95


def test_blank_amp_variables_mean_defaults(monkeypatch, tmp_path):
    """Workbench exports a field left blank as an empty string: that must mean "default", not crash."""
    from semantic_forge.app_settings import AppSettings
    for k in ("SF_MODE", "SF_AUTH_MODE", "SF_TRUSTED_USER_HEADER", "SF_ADMIN_USERS", "SF_SECRET_KEY"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("SF_DATA_DIR", str(tmp_path))
    s = AppSettings()
    assert s.mode.value == "demo" and s.auth_mode.value == "local" and s.problems() == []
    monkeypatch.setenv("SF_MODE", "enterprise")
    assert len(AppSettings().problems()) == 3          # enterprise with blanks fails closed, with reasons


def test_deployer_is_default_admin_and_local_user(monkeypatch, tmp_path):
    """The AMP setup job records who deployed it; that person is the administrator unless SF_ADMIN_USERS says otherwise."""
    from semantic_forge.app_settings import AppSettings, record_deployer
    for k in ("SF_ADMIN_USERS", "SF_LOCAL_USER", "SF_AUTH_MODE", "SF_MODE", "CDSW_PROJECT_ID", "CDSW_APP_PORT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PROJECT_OWNER", "mohamed.shams")
    monkeypatch.setenv("HADOOP_USER_NAME", "mshams")
    assert record_deployer(tmp_path) == ["mohamed.shams", "mshams"]
    monkeypatch.setenv("PROJECT_OWNER", "someone.else")          # a later run by another person changes nothing
    monkeypatch.setenv("HADOOP_USER_NAME", "else")
    assert record_deployer(tmp_path) == ["mohamed.shams", "mshams"]
    s = AppSettings()
    assert s.admins == {"mohamed.shams", "mshams"} and s.local_username == "mohamed.shams"
    monkeypatch.setenv("SF_ADMIN_USERS", "ops")                   # an explicit list wins
    assert AppSettings().admins == {"ops"}
    monkeypatch.delenv("PROJECT_OWNER")
    monkeypatch.delenv("HADOOP_USER_NAME")
    (tmp_path / ".deployer.json").unlink()
    monkeypatch.delenv("SF_ADMIN_USERS")
    assert AppSettings().local_username == "demo-admin" and AppSettings().admins == set()   # off Workbench: unchanged


def test_workbench_sign_in_is_the_default_on_workbench(monkeypatch, tmp_path):
    from semantic_forge.app_settings import AppSettings, AuthMode
    monkeypatch.setenv("SF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CDSW_PROJECT_ID", "p1")
    monkeypatch.setenv("SF_AUTH_MODE", "")                         # the AMP field left blank
    assert AppSettings().auth_mode is AuthMode.WORKBENCH


def test_secret_key_accepts_fernet_keys_and_long_passphrases(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet

    from semantic_forge.app_settings import AppSettings, fernet_key
    k = Fernet.generate_key().decode()
    assert fernet_key(k) == (k.encode(), "fernet")
    raw, kind = fernet_key("correct horse battery staple")
    assert kind == "passphrase" and Fernet(raw).decrypt(Fernet(raw).encrypt(b"x")) == b"x"
    assert fernet_key("correct horse battery staple")[0] == raw               # stable across restarts
    monkeypatch.setenv("SF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SF_SECRET_KEY", "short")
    assert AppSettings().problems() == []                                     # demo: falls back to the generated key
    from semantic_forge.db import Database
    from semantic_forge.security.secrets import SecretStore
    st = SecretStore(AppSettings(), Database(f"sqlite:///{tmp_path}/x.db"))
    assert st.key_source == "generated-demo-key" and (tmp_path / ".sf-demo-secret.key").exists()
    monkeypatch.setenv("SF_MODE", "enterprise")
    assert any("too short" in p for p in AppSettings().problems())            # enterprise: a bad key never starts
