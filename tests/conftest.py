from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

CLEAN_ENV_PREFIXES = ("HELIOS_", "SF_", "IMPALA_", "WORKLOAD_", "ATLAS_", "INFERENCE_", "CDSW_", "LLM_PROVIDER",
                      "ANTHROPIC_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for k in list(os.environ):
        if k.startswith(CLEAN_ENV_PREFIXES):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)   # no stray helios.toml
    from semantic_forge.app_settings import get_app_settings
    get_app_settings.cache_clear()
    yield
    get_app_settings.cache_clear()


def make_client(tmp_path: Path, **env: str) -> TestClient:
    from semantic_forge.app_settings import AppSettings
    from semantic_forge.main import create_app
    os.environ["SF_DATA_DIR"] = str(tmp_path / "data")
    for k, v in env.items():
        os.environ[k] = v
    return TestClient(create_app(AppSettings()))


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


@pytest.fixture(scope="session")
def demo_warehouse(tmp_path_factory) -> Path:
    from semantic_forge.demo.refinery import generate
    path = tmp_path_factory.mktemp("demo") / "refinery_warehouse.duckdb"
    generate.build(path)
    return path
