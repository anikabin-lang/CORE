"""Integration tests against a real PostgreSQL 18.

Connection settings come from the same place as the app: ``DATABASE_URL``, or
the ``POSTGRES_*`` values in ``infrastructure/.env`` (start the Compose stack
first). Without a reachable database these tests are skipped locally, but they
**fail** in CI (``CI=true``) or when ``CORE_REQUIRE_DB_TESTS=1``, so a green CI
run always includes them.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.engine import URL

from app.core.config import load_settings
from app.core.db import Database


def _db_tests_required() -> bool:
    return os.environ.get("CI", "").lower() == "true" or os.environ.get(
        "CORE_REQUIRE_DB_TESTS", ""
    ) in ("1", "true")


def _unavailable(reason: str) -> None:
    if _db_tests_required():
        pytest.fail(f"PostgreSQL is required for integration tests: {reason}")
    pytest.skip(f"PostgreSQL not available ({reason}); start infrastructure/ Compose stack")


@pytest.fixture
def database_url() -> URL:
    url = load_settings().database
    if url is None:
        _unavailable("no DATABASE_URL or POSTGRES_PASSWORD configured")
    assert url is not None
    return url


@pytest.fixture
async def single_connection_db(database_url: URL) -> AsyncIterator[Database]:
    """A pool of exactly one connection, so consecutive sessions reuse it."""
    db = Database(database_url, pool_size=1, max_overflow=0, application_name="core-tests")
    try:
        await db.ping()
    except Exception as exc:
        await db.dispose()
        _unavailable(f"{type(exc).__name__}: cannot connect")
    yield db
    await db.dispose()
