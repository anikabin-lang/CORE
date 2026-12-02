from __future__ import annotations

import pytest

from app.core.config import Settings

# Every variable Settings and AdminSettings read. Tests clear them so a developer's shell or
# infrastructure/.env can never make a test pass by accident.
SETTINGS_ENV_VARS = [
    "APP_ENV",
    "LOG_LEVEL",
    "LOG_FORMAT",
    "API_HOST",
    "API_PORT",
    "DATABASE_URL",
    "MIGRATION_DATABASE_URL",
    "CORE_APP_PASSWORD",
    "CORE_MIGRATOR_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "DB_POOL_SIZE",
    "DB_MAX_OVERFLOW",
    "DB_POOL_TIMEOUT_S",
    "DB_CONNECT_TIMEOUT_S",
    "READINESS_TIMEOUT_S",
]


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.fixture
def no_db_settings(clean_env: pytest.MonkeyPatch) -> Settings:
    """Settings for a local app with no database, isolated from any .env file."""
    return Settings(_env_file=None, app_env="test")
