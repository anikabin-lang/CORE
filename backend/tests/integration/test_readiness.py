from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.engine import URL

from app.core.config import Settings
from app.main import create_app
from tests.testdb import TestDatabase

pytestmark = pytest.mark.integration


def _settings_for(url: URL) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr(url.render_as_string(hide_password=False)),
    )


def test_readyz_as_core_app(test_database: TestDatabase, clean_env: pytest.MonkeyPatch) -> None:
    with TestClient(create_app(_settings_for(test_database.app_url))) as client:
        r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "checks": {"database": "ok"}}


@pytest.mark.parametrize("identity", ["admin_url", "migrator_url"])
def test_readyz_refuses_a_role_that_bypasses_rls(
    test_database: TestDatabase, clean_env: pytest.MonkeyPatch, identity: str
) -> None:
    # A superuser, or core_migrator (BYPASSRLS and table owner), must never serve traffic.
    url: URL = getattr(test_database, identity)
    with TestClient(create_app(_settings_for(url)), raise_server_exceptions=False) as client:
        r = client.get("/readyz")
    assert r.status_code == 503
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "database_role_unsafe"
    assert url.password is not None
    assert url.password not in r.text


def test_readyz_reports_unreachable_database(clean_env: pytest.MonkeyPatch) -> None:
    # A port nothing listens on: readiness must say 503, not pretend to be healthy.
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("postgresql+asyncpg://core_app:x@127.0.0.1:1/core"),
        readiness_timeout_s=2.0,
        db_connect_timeout_s=1.0,
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        r = client.get("/readyz")
    assert r.status_code == 503
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "database_unavailable"
    assert "x@127.0.0.1" not in r.text
