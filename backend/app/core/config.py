"""Application configuration (pydantic-settings).

This is the only module that reads the process environment (BACKEND_GUIDELINES §7).

Three database identities exist (AUTH_AND_ACCESS_CONTROL.md §5.2), and each
process uses exactly one:

* **API and worker** connect as ``core_app`` (no BYPASSRLS, owns nothing):
  ``DATABASE_URL``, or built from ``POSTGRES_HOST/PORT/DB`` + ``CORE_APP_PASSWORD``.
* **Alembic** connects as ``core_migrator``: ``MIGRATION_DATABASE_URL``, or built
  from ``POSTGRES_HOST/PORT/DB`` + ``CORE_MIGRATOR_PASSWORD``.
* **The one-off bootstrap** (``python -m app.admin.bootstrap``) connects as the
  PostgreSQL superuser from ``POSTGRES_USER/POSTGRES_PASSWORD`` to create the
  roles and the ``core`` schema. Nothing else uses the superuser.

For ``APP_ENV`` ``local`` and ``test`` the values are also read from
``infrastructure/.env``, the git-ignored file the Compose stack already uses,
so no password is copied into a second file. Staging and production must
configure the database explicitly.
"""

from __future__ import annotations

import os
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

REPO_ROOT = Path(__file__).resolve().parents[3]
INFRASTRUCTURE_ENV_FILE = REPO_ROOT / "infrastructure" / ".env"

AppEnv = Literal["local", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
ASYNC_DRIVER = "postgresql+asyncpg"

APP_ROLE = "core_app"
MIGRATOR_ROLE = "core_migrator"
JOB_CLAIMER_ROLE = "core_job_claimer"

_SETTINGS_CONFIG = SettingsConfigDict(
    extra="ignore",  # infrastructure/.env also holds S3_* and image settings
    case_sensitive=False,
    frozen=True,
    hide_input_in_errors=True,  # never echo values (e.g. a DATABASE_URL password)
)


def _validate_async_url(name: str, value: SecretStr | None) -> SecretStr | None:
    if value is None or not value.get_secret_value().strip():
        return None
    try:
        url = make_url(value.get_secret_value())
    except ArgumentError:
        # Never echo the value: it may contain a password.
        raise ValueError(f"{name} is not a valid database URL") from None
    if url.drivername != ASYNC_DRIVER:
        raise ValueError(f"{name} must use the {ASYNC_DRIVER} driver")
    return value


def _blank_is_none(value: SecretStr | None) -> SecretStr | None:
    if value is None or not value.get_secret_value():
        return None
    return value


class Settings(BaseSettings):
    model_config = _SETTINGS_CONFIG

    app_env: AppEnv = "local"
    log_level: LogLevel = "INFO"
    log_format: Literal["json", "console"] = "json"

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)

    # Where the database lives (shared by every identity).
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "core"

    # API / worker identity.
    database_url: SecretStr | None = None
    core_app_password: SecretStr | None = None

    # Migration identity.
    migration_database_url: SecretStr | None = None
    core_migrator_password: SecretStr | None = None

    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_timeout_s: float = Field(default=10.0, gt=0)
    db_connect_timeout_s: float = Field(default=5.0, gt=0)
    readiness_timeout_s: float = Field(default=2.0, gt=0)

    @field_validator("database_url", mode="after")
    @classmethod
    def _check_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        return _validate_async_url("DATABASE_URL", value)

    @field_validator("migration_database_url", mode="after")
    @classmethod
    def _check_migration_url(cls, value: SecretStr | None) -> SecretStr | None:
        return _validate_async_url("MIGRATION_DATABASE_URL", value)

    @field_validator("core_app_password", "core_migrator_password", mode="after")
    @classmethod
    def _blank_password_is_unset(cls, value: SecretStr | None) -> SecretStr | None:
        return _blank_is_none(value)

    @model_validator(mode="after")
    def _require_database_outside_local(self) -> Settings:
        if self.app_env in ("staging", "production") and self.database is None:
            raise ValueError(
                f"APP_ENV={self.app_env} requires DATABASE_URL or CORE_APP_PASSWORD to be set"
            )
        return self

    def _role_url(self, user: str, password: SecretStr | None) -> URL | None:
        if password is None:
            return None
        return URL.create(
            ASYNC_DRIVER,
            username=user,
            password=password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @cached_property
    def database(self) -> URL | None:
        """The API/worker URL (role ``core_app``), or None when not configured."""
        if self.database_url is not None:
            return make_url(self.database_url.get_secret_value())
        return self._role_url(APP_ROLE, self.core_app_password)

    @cached_property
    def migration_database(self) -> URL | None:
        """The Alembic URL (role ``core_migrator``), or None when not configured."""
        if self.migration_database_url is not None:
            return make_url(self.migration_database_url.get_secret_value())
        return self._role_url(MIGRATOR_ROLE, self.core_migrator_password)

    @property
    def database_display(self) -> str:
        """The API database URL with the password hidden, safe for logs."""
        url = self.database
        return "not configured" if url is None else url.render_as_string(hide_password=True)


class AdminSettings(BaseSettings):
    """Settings for the one-off database bootstrap only (never used by the API)."""

    model_config = _SETTINGS_CONFIG

    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "core"
    postgres_user: str = "core"
    postgres_password: SecretStr | None = None
    core_app_password: SecretStr | None = None
    core_migrator_password: SecretStr | None = None

    @field_validator("postgres_password", "core_app_password", "core_migrator_password")
    @classmethod
    def _blank_password_is_unset(cls, value: SecretStr | None) -> SecretStr | None:
        return _blank_is_none(value)

    def admin_url(self, database: str | None = None) -> URL:
        if self.postgres_password is None:
            raise ValueError("POSTGRES_PASSWORD is required for the bootstrap")
        return URL.create(
            ASYNC_DRIVER,
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=database or self.postgres_db,
        )


def _env_file() -> Path | None:
    app_env = os.environ.get("APP_ENV", "local").strip().lower()
    use_infra_env = app_env in ("local", "test") and INFRASTRUCTURE_ENV_FILE.is_file()
    return INFRASTRUCTURE_ENV_FILE if use_infra_env else None


def load_settings() -> Settings:
    """Load settings from the environment (and infrastructure/.env for local and test)."""
    return Settings(_env_file=_env_file())


def load_admin_settings() -> AdminSettings:
    return AdminSettings(_env_file=_env_file())
