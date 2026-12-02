"""S3 settings shared by the local infrastructure scripts.

Everything about the storage service comes from S3_* environment variables, so
any S3-compatible implementation can be substituted without code changes. The
backend will read the same variables (Phase 1.1, Task 02 onwards).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import boto3
from botocore.client import BaseClient
from botocore.config import Config


def _load_dotenv() -> None:
    """Load infrastructure/.env for host runs without overriding real env vars."""
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required setting {name} (see infrastructure/.env.example)")
    return value


@dataclass(frozen=True)
class S3Settings:
    endpoint_url: str           # used by this process for its own API calls
    public_endpoint_url: str    # used to sign URLs for the browser
    internal_endpoint_url: str  # used to sign URLs for other containers
    bucket: str
    region: str
    addressing_style: str
    access_key_id: str
    secret_access_key: str
    cors_allowed_origins: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "S3Settings":
        _load_dotenv()
        origins = tuple(
            o.strip()
            for o in os.environ.get("S3_CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
            if o.strip()
        )
        return cls(
            endpoint_url=_require("S3_ENDPOINT_URL"),
            public_endpoint_url=_require("S3_PUBLIC_ENDPOINT_URL"),
            internal_endpoint_url=_require("S3_INTERNAL_ENDPOINT_URL"),
            bucket=_require("S3_BUCKET"),
            region=os.environ.get("S3_REGION", "us-east-1"),
            addressing_style=os.environ.get("S3_ADDRESSING_STYLE", "path"),
            access_key_id=_require("S3_ACCESS_KEY_ID"),
            secret_access_key=_require("S3_SECRET_ACCESS_KEY"),
            cors_allowed_origins=origins,
        )

    def client(self, endpoint_url: str | None = None) -> BaseClient:
        """An S3 client. Pass a different endpoint to sign URLs for another audience."""
        return boto3.client(
            "s3",
            endpoint_url=endpoint_url or self.endpoint_url,
            region_name=self.region,
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": self.addressing_style},
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=30,
            ),
        )
