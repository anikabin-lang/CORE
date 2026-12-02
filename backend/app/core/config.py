"""Application configuration (pydantic-settings).

This is the only module that reads the process environment (BACKEND_GUIDELINES §7).

Database settings come from, in order of precedence:

1. ``DATABASE_URL`` (``postgresql+asyncpg://…``), if set;
2. otherwise the ``POSTGRES_*`` variables. For ``APP_ENV`` ``local`` and ``test``
   they are also read from ``infrastructure/.env``, the file the Compose stack
   already uses, so the password is never copied into a second file.

Staging and production must configure the database explicitly; local and test
may start without one (readiness then reports it as not configured).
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


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore",  # infrastructure/.env also holds S3_* and image settings
        case_sensitive=False,
        frozen=True,
        hide_input_in_errors=True,  # never echo values (e.g. a DATABASE_URL password)
    )

    app_env: AppEnv = "local"
    log_level: LogLevel = "INFO"
    log_format: Literal["json", "console"] = "json"

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)

    database_url: SecretStr | None = None
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "core"
    postgres_user: str = "core"
    postgres_password: SecretStr | None = None

    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_timeout_s: float = Field(default=10.0, gt=0)
    db_connect_timeout_s: float = Field(default=5.0, gt=0)
    readiness_timeout_s: float = Field(default=2.0, gt=0)

    @field_validator("database_url", mode="after")
    @classmethod
    def _check_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError:
            # Never echo the value: it may contain a password.
            raise ValueError("DATABASE_URL is not a valid database URL") from None
        if url.drivername != ASYNC_DRIVER:
            raise ValueError(f"DATABASE_URL must use the {ASYNC_DRIVER} driver")
        return value

    @field_validator("postgres_password", mode="after")
    @classmethod
    def _blank_password_is_unset(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value():
            return None
        return value

    @model_validator(mode="after")
    def _require_database_outside_local(self) -> Settings:
        if self.app_env in ("staging", "production") and self.database is None:
            raise ValueError(
                f"APP_ENV={self.app_env} requires DATABASE_URL or POSTGRES_PASSWORD to be set"
            )
        return self

    @cached_property
    def database(self) -> URL | None:
        """The SQLAlchemy URL for PostgreSQL, or None when no database is configured."""
        if self.database_url is not None:
            return make_url(self.database_url.get_secret_value())
        if self.postgres_password is None:
            return None
        return URL.create(
            ASYNC_DRIVER,
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def database_display(self) -> str:
        """The database URL with the password hidden, safe for logs."""
        url = self.database
        return "not configured" if url is None else url.render_as_string(hide_password=True)


def load_settings() -> Settings:
    """Load settings from the environment (and infrastructure/.env for local and test)."""
    app_env = os.environ.get("APP_ENV", "local").strip().lower()
    use_infra_env = app_env in ("local", "test") and INFRASTRUCTURE_ENV_FILE.is_file()
    return Settings(_env_file=INFRASTRUCTURE_ENV_FILE if use_infra_env else None)
