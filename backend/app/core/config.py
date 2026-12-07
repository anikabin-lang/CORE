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

import ipaddress
import os
from functools import cached_property
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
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

    # Authentication (AUTH_AND_ACCESS_CONTROL.md §4).
    session_idle_timeout_s: int = Field(default=12 * 3600, ge=60)
    session_absolute_timeout_s: int = Field(default=7 * 24 * 3600, ge=300)
    # None: Secure cookies everywhere except APP_ENV local/test (plain http://localhost).
    session_cookie_secure: bool | None = None
    # Argon2id cost (RFC 9106 second recommendation by default). Lower values
    # are accepted only for APP_ENV=test, to keep the test suite fast.
    password_hash_time_cost: int = Field(default=3, ge=1)
    password_hash_memory_kib: int = Field(default=64 * 1024, ge=8)
    password_hash_parallelism: int = Field(default=4, ge=1)
    # Login throttling (per account and per client IP, stored in PostgreSQL).
    login_window_s: int = Field(default=15 * 60, ge=1)
    login_max_attempts_per_account: int = Field(default=5, ge=1)
    login_max_attempts_per_ip: int = Field(default=50, ge=1)
    # Public self-registration (D-047). Fail-closed by default; enable explicitly
    # via PUBLIC_REGISTRATION_ENABLED=true in local dev or competition deployment.
    public_registration_enabled: bool = False
    register_window_s: int = Field(default=15 * 60, ge=1)
    register_max_attempts_per_ip: int = Field(default=20, ge=1)
    register_max_attempts_per_email: int = Field(default=5, ge=1)
    # Reverse-proxy CIDRs whose X-Forwarded-For header is trusted. Empty by default:
    # forwarded headers are ignored until a hosting proxy is explicitly configured.
    trusted_proxy_cidrs: Annotated[tuple[str, ...], NoDecode] = ()
    # Invitations.
    invitation_ttl_s: int = Field(default=7 * 24 * 3600, ge=60)
    # Where the browser app lives; invitation links point here.
    public_app_url: str = "http://localhost:5173"
    # "console" prints development e-mails to stdout (local/test only);
    # "disabled" refuses to send. None: console locally, disabled when hosted.
    # A real provider is a later task.
    email_backend: Literal["console", "disabled"] | None = None
    # Background worker (python -m app.worker; D-025). WORKER_ID defaults to
    # "<hostname>-<pid>". The lease is how long a claim lasts without a
    # heartbeat; a heartbeat renews it, at most every half lease.
    worker_id: str | None = Field(default=None, min_length=1, max_length=200)
    worker_poll_interval_s: float = Field(default=2.0, gt=0, le=300)
    worker_shutdown_grace_s: float = Field(default=30.0, ge=0, le=3600)
    job_lease_s: int = Field(default=60, ge=30, le=3600)
    job_heartbeat_interval_s: float = Field(default=20.0, gt=0)
    job_max_attempts: int = Field(default=3, ge=1, le=20)
    job_backoff_base_s: float = Field(default=30.0, gt=0)
    job_backoff_max_s: float = Field(default=3600.0, gt=0)

    # Object storage (S3 API only, FILE_STORAGE_AND_MEDIA.md §1; same S3_*
    # variables as infrastructure/.env). The API and worker call S3 at
    # S3_ENDPOINT_URL; URLs for the browser are signed for S3_PUBLIC_ENDPOINT_URL.
    s3_endpoint_url: str | None = None
    s3_public_endpoint_url: str | None = None
    s3_internal_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_region: str = "us-east-1"
    s3_addressing_style: Literal["path", "virtual"] = "path"
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_max_concurrency: int = Field(default=8, ge=1, le=64)
    s3_connect_timeout_s: float = Field(default=5.0, gt=0)
    s3_read_timeout_s: float = Field(default=60.0, gt=0)

    # Media (D-026). Limits per kind, upload window and URL lifetimes.
    media_max_image_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    media_max_video_bytes: int = Field(default=500 * 1024 * 1024, ge=1)
    media_max_document_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    media_max_files_per_intent: int = Field(default=20, ge=1, le=100)
    media_upload_window_s: int = Field(default=24 * 3600, ge=60)
    media_upload_url_ttl_s: int = Field(default=15 * 60, ge=10, le=7 * 24 * 3600)
    media_download_url_ttl_s: int = Field(default=10 * 60, ge=10, le=24 * 3600)
    # Above the threshold the browser uploads in parts of MULTIPART_PART_BYTES.
    media_multipart_threshold_bytes: int = Field(default=16 * 1024 * 1024, ge=5 * 1024 * 1024)
    media_multipart_part_bytes: int = Field(
        default=16 * 1024 * 1024, ge=5 * 1024 * 1024, le=1024 * 1024 * 1024
    )
    media_heic_enabled: bool = True
    # Renditions: the preview is the upright, metadata-free JPEG used for
    # display and (Task 08) inference; its long edge is still to be decided.
    media_preview_max_px: int = Field(default=2048, ge=64, le=16384)
    media_thumbnail_max_px: int = Field(default=512, ge=32, le=4096)
    media_jpeg_quality: int = Field(default=85, ge=50, le=95)
    media_max_image_pixels: int = Field(default=100_000_000, ge=1_000_000)
    # Video processing limits (UX-4).
    media_video_max_duration_s: int = Field(default=300, ge=1, le=3600)
    media_video_frame_interval_s: float = Field(default=2.0, gt=0, le=60)
    media_video_max_frames: int = Field(default=24, ge=1, le=120)
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"

    # Inference (D-046, D-050): the inference service at INFERENCE_URL, which
    # fetches media through URLs signed for S3_ENDPOINT_URL.
    inference_url: str = Field(default="http://127.0.0.1:8100", pattern=r"^https?://[^\s?#]+$")
    # Shared secret sent as a Bearer token when the model service requires one (D-054).
    inference_api_token: SecretStr | None = None
    # One HTTP call to the model service; a serverless host may need a cold start first.
    inference_timeout_s: float = Field(default=60.0, gt=0, le=600)
    # Inputs per chunk (one inference request each); still to be decided.
    inference_chunk_size: int = Field(default=8, ge=1, le=64)
    inference_max_media_per_run: int = Field(default=200, ge=1, le=1000)
    inference_min_confidence: float = Field(default=0.25, ge=0, le=1)
    # Lifetime of the rendition URLs signed for each attempt (DATA_FLOW §5.3).
    inference_media_url_ttl_s: int = Field(default=3600, ge=60, le=7 * 24 * 3600)
    # How long one attempt polls an accepted request before it is retried.
    inference_poll_interval_s: float = Field(default=1.0, gt=0, le=60)
    inference_poll_timeout_s: float = Field(default=60.0, gt=0, le=3600)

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

    @field_validator("trusted_proxy_cidrs", mode="before")
    @classmethod
    def _parse_trusted_proxy_cidrs(cls, value: object) -> object:
        if isinstance(value, str):
            parts = [item.strip() for item in value.split(",") if item.strip()]
            return tuple(parts)
        return value

    @field_validator("trusted_proxy_cidrs", mode="after")
    @classmethod
    def _validate_trusted_proxy_cidrs(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for raw in value:
            try:
                ipaddress.ip_network(raw, strict=False)
            except ValueError:
                raise ValueError(f"invalid TRUSTED_PROXY_CIDRS entry: {raw!r}") from None
        return value

    @model_validator(mode="after")
    def _require_database_outside_local(self) -> Settings:
        if self.app_env in ("staging", "production") and self.database is None:
            raise ValueError(
                f"APP_ENV={self.app_env} requires DATABASE_URL or CORE_APP_PASSWORD to be set"
            )
        return self

    @model_validator(mode="after")
    def _check_auth_settings(self) -> Settings:
        hosted = self.app_env in ("staging", "production")
        if self.app_env != "test" and (
            self.password_hash_time_cost < 2 or self.password_hash_memory_kib < 19 * 1024
        ):
            raise ValueError("password hashing below the minimum cost is allowed only in tests")
        if hosted and self.session_cookie_secure is False:
            raise ValueError(f"APP_ENV={self.app_env} requires secure session cookies")
        if hosted and self.email_backend == "console":
            raise ValueError(f"APP_ENV={self.app_env} cannot use the console e-mail backend")
        if self.session_absolute_timeout_s < self.session_idle_timeout_s:
            raise ValueError("SESSION_ABSOLUTE_TIMEOUT_S must not be below the idle timeout")
        return self

    @model_validator(mode="after")
    def _check_worker_settings(self) -> Settings:
        if self.job_heartbeat_interval_s * 2 >= self.job_lease_s:
            raise ValueError("JOB_HEARTBEAT_INTERVAL_S must be below half of JOB_LEASE_S")
        if self.job_backoff_max_s < self.job_backoff_base_s:
            raise ValueError("JOB_BACKOFF_MAX_S must not be below JOB_BACKOFF_BASE_S")
        return self

    @field_validator("inference_api_token", mode="after")
    @classmethod
    def _blank_inference_token_is_unset(cls, value: SecretStr | None) -> SecretStr | None:
        return _blank_is_none(value)

    @field_validator("s3_access_key_id", "s3_secret_access_key", mode="after")
    @classmethod
    def _blank_s3_secret_is_unset(cls, value: SecretStr | None) -> SecretStr | None:
        return _blank_is_none(value)

    @model_validator(mode="after")
    def _check_media_settings(self) -> Settings:
        if self.media_multipart_part_bytes > self.media_multipart_threshold_bytes:
            raise ValueError("MEDIA_MULTIPART_PART_BYTES must not exceed the multipart threshold")
        largest = max(
            self.media_max_image_bytes, self.media_max_video_bytes, self.media_max_document_bytes
        )
        if largest > self.media_multipart_part_bytes * 10_000:
            raise ValueError("a maximum media size needs more than 10000 multipart parts")
        if self.media_thumbnail_max_px > self.media_preview_max_px:
            raise ValueError("MEDIA_THUMBNAIL_MAX_PX must not exceed MEDIA_PREVIEW_MAX_PX")
        if self.inference_poll_interval_s > self.inference_poll_timeout_s:
            raise ValueError("INFERENCE_POLL_INTERVAL_S must not exceed INFERENCE_POLL_TIMEOUT_S")
        return self

    @property
    def storage_configured(self) -> bool:
        return None not in (
            self.s3_endpoint_url,
            self.s3_public_endpoint_url,
            self.s3_bucket,
            self.s3_access_key_id,
            self.s3_secret_access_key,
        )

    @property
    def email_delivery(self) -> Literal["console", "disabled"]:
        if self.email_backend is not None:
            return self.email_backend
        return "console" if self.app_env in ("local", "test") else "disabled"

    @property
    def cookies_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.app_env not in ("local", "test")

    @cached_property
    def trusted_proxy_networks(
        self,
    ) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        return tuple(ipaddress.ip_network(raw, strict=False) for raw in self.trusted_proxy_cidrs)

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
