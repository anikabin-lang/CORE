from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core import config as config_module
from app.core.config import Settings, load_settings


def test_defaults_without_database(clean_env: pytest.MonkeyPatch) -> None:
    s = Settings(_env_file=None)
    assert s.app_env == "local"
    assert s.database is None
    assert s.database_display == "not configured"


def test_database_url_from_postgres_variables(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("POSTGRES_PORT", "5435")
    clean_env.setenv("POSTGRES_PASSWORD", "s3cr3t-value")
    s = Settings(_env_file=None)
    assert s.database is not None
    assert s.database.drivername == "postgresql+asyncpg"
    assert s.database.port == 5435
    assert s.database.host == "localhost"
    assert s.database.username == "core"
    assert s.database.database == "core"
    assert "s3cr3t-value" not in s.database_display
    assert "s3cr3t-value" not in repr(s)


def test_explicit_database_url_wins(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("POSTGRES_PASSWORD", "ignored")
    clean_env.setenv("DATABASE_URL", "postgresql+asyncpg://app:pw@db.internal:6543/coredb")
    s = Settings(_env_file=None)
    assert s.database is not None
    assert (s.database.host, s.database.port, s.database.database) == (
        "db.internal",
        6543,
        "coredb",
    )


def test_rejects_wrong_driver_without_leaking_password(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://app:leakme123@localhost/core")
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    assert "postgresql+asyncpg" in str(info.value)
    assert "leakme123" not in str(info.value)


def test_rejects_garbage_database_url(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "not a url with pass:leakme456")
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    assert "leakme456" not in str(info.value)


@pytest.mark.parametrize("env", ["staging", "production"])
def test_hosted_environments_require_database(clean_env: pytest.MonkeyPatch, env: str) -> None:
    clean_env.setenv("APP_ENV", env)
    with pytest.raises(ValidationError, match="requires DATABASE_URL"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("name", "value"),
    [("APP_ENV", "dev"), ("LOG_LEVEL", "LOUD"), ("API_PORT", "0"), ("DB_POOL_SIZE", "0")],
)
def test_invalid_values_rejected(clean_env: pytest.MonkeyPatch, name: str, value: str) -> None:
    clean_env.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_load_settings_reads_infrastructure_env_locally(
    clean_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "POSTGRES_PORT=5999\nPOSTGRES_PASSWORD=from-file\nS3_BUCKET=ignored-extra\n",
        encoding="utf-8",
    )
    clean_env.setattr(config_module, "INFRASTRUCTURE_ENV_FILE", env_file)
    s = load_settings()
    assert s.database is not None
    assert s.database.port == 5999


def test_load_settings_ignores_infrastructure_env_in_production(
    clean_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_PASSWORD=from-file\n", encoding="utf-8")
    clean_env.setattr(config_module, "INFRASTRUCTURE_ENV_FILE", env_file)
    clean_env.setenv("APP_ENV", "production")
    with pytest.raises(ValidationError, match="requires DATABASE_URL"):
        load_settings()
