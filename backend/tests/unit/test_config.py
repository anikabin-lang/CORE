from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core import config as config_module
from app.core.config import AdminSettings, Settings, load_settings


def test_defaults_without_database(clean_env: pytest.MonkeyPatch) -> None:
    s = Settings(_env_file=None)
    assert s.app_env == "local"
    assert s.database is None
    assert s.database_display == "not configured"
    assert s.public_registration_enabled is False
    assert s.trusted_proxy_cidrs == ()
    assert s.trusted_proxy_networks == ()


def test_public_registration_and_trusted_proxy_parsing(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("PUBLIC_REGISTRATION_ENABLED", "true")
    clean_env.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8, 127.0.0.1/32")
    s = Settings(_env_file=None)
    assert s.public_registration_enabled is True
    assert s.trusted_proxy_cidrs == ("10.0.0.0/8", "127.0.0.1/32")
    assert len(s.trusted_proxy_networks) == 2

    clean_env.setenv("TRUSTED_PROXY_CIDRS", "not-a-cidr")
    with pytest.raises(ValidationError, match="TRUSTED_PROXY_CIDRS"):
        Settings(_env_file=None)


def test_app_database_is_core_app(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("POSTGRES_PORT", "5435")
    clean_env.setenv("CORE_APP_PASSWORD", "s3cr3t-value")
    s = Settings(_env_file=None)
    assert s.database is not None
    assert s.database.drivername == "postgresql+asyncpg"
    assert s.database.port == 5435
    assert s.database.host == "localhost"
    assert s.database.username == "core_app"
    assert s.database.database == "core"
    assert "s3cr3t-value" not in s.database_display
    assert "s3cr3t-value" not in repr(s)


def test_superuser_password_never_configures_the_app(clean_env: pytest.MonkeyPatch) -> None:
    # POSTGRES_USER/POSTGRES_PASSWORD belong to the bootstrap only.
    clean_env.setenv("POSTGRES_PASSWORD", "superuser-secret")
    s = Settings(_env_file=None)
    assert s.database is None
    assert s.migration_database is None


def test_migration_database_is_core_migrator(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("CORE_MIGRATOR_PASSWORD", "m1grator-secret")
    s = Settings(_env_file=None)
    assert s.database is None
    assert s.migration_database is not None
    assert s.migration_database.username == "core_migrator"
    assert "m1grator-secret" not in repr(s)


def test_explicit_migration_url_wins_and_is_validated(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("CORE_MIGRATOR_PASSWORD", "ignored")
    clean_env.setenv("MIGRATION_DATABASE_URL", "postgresql+asyncpg://m:pw@db.internal/x")
    s = Settings(_env_file=None)
    assert s.migration_database is not None
    assert s.migration_database.host == "db.internal"
    clean_env.setenv("MIGRATION_DATABASE_URL", "postgresql://m:leak789@db.internal/x")
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    assert "leak789" not in str(info.value)


def test_admin_settings_are_separate(clean_env: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
        AdminSettings(_env_file=None).admin_url()
    clean_env.setenv("POSTGRES_PASSWORD", "admin-secret")
    admin = AdminSettings(_env_file=None)
    assert admin.admin_url().username == "core"
    assert admin.admin_url("postgres").database == "postgres"
    assert "admin-secret" not in repr(admin)


def test_explicit_database_url_wins(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("CORE_APP_PASSWORD", "ignored")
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
        "POSTGRES_PORT=5999\nCORE_APP_PASSWORD=from-file\nS3_BUCKET=ignored-extra\n",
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
    env_file.write_text("CORE_APP_PASSWORD=from-file\n", encoding="utf-8")
    clean_env.setattr(config_module, "INFRASTRUCTURE_ENV_FILE", env_file)
    clean_env.setenv("APP_ENV", "production")
    with pytest.raises(ValidationError, match="requires DATABASE_URL"):
        load_settings()
