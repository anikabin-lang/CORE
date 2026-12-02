from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.engine import URL

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def test_readyz_with_real_database(
    database_url: URL, single_connection_db: object, clean_env: pytest.MonkeyPatch
) -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr(database_url.render_as_string(hide_password=False)),
    )
    with TestClient(create_app(settings)) as client:
        r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_readyz_reports_unreachable_database(clean_env: pytest.MonkeyPatch) -> None:
    # A port nothing listens on: readiness must say 503, not pretend to be healthy.
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("postgresql+asyncpg://core:x@127.0.0.1:1/core"),
        readiness_timeout_s=2.0,
        db_connect_timeout_s=1.0,
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        r = client.get("/readyz")
    assert r.status_code == 503
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "database_unavailable"
    assert "x@127.0.0.1" not in r.text
