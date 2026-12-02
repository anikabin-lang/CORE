"""Integration tests against a real, dedicated PostgreSQL 18 **test** database.

Once per session the guarded test database (see ``tests/testdb.py``) is
dropped, recreated, bootstrapped and migrated to ``head`` as ``core_migrator``.
Tests then connect as ``core_app``, the role the API uses; the ``app_db``
fixtures verify that identity before any test runs.

Without a reachable database these tests are skipped locally, but they
**fail** in CI (``CI=true``) or when ``CORE_REQUIRE_DB_TESTS=1``. An unsafe
test configuration always fails, never skips.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
from alembic import command
from sqlalchemy import text

from app.core.config import APP_ROLE, Settings, load_admin_settings, load_settings
from app.core.db import Database
from tests.testdb import (
    RolePasswordMismatchError,
    TestDatabase,
    TestDatabaseNotConfiguredError,
    UnsafeTestDatabaseError,
    alembic_config,
    check_test_database,
    recreate_and_bootstrap,
    resolve_test_database,
)


def _db_tests_required() -> bool:
    return os.environ.get("CI", "").lower() == "true" or os.environ.get(
        "CORE_REQUIRE_DB_TESTS", ""
    ) in ("1", "true")


def _unavailable(reason: str) -> None:
    if _db_tests_required():
        pytest.fail(f"PostgreSQL is required for integration tests: {reason}")
    pytest.skip(f"PostgreSQL not available ({reason}); start infrastructure/ Compose stack")


@pytest.fixture(scope="session")
def dev_settings() -> Settings:
    """The development settings, used only so the guard can refuse them."""
    return load_settings()


@pytest.fixture(scope="session")
def test_database_config(dev_settings: Settings) -> TestDatabase:
    try:
        test_db = resolve_test_database(os.environ, dev_settings, load_admin_settings())
        check_test_database(test_db, dev_settings)
    except UnsafeTestDatabaseError as exc:
        pytest.fail(f"unsafe test database configuration: {exc}")
    except TestDatabaseNotConfiguredError as exc:
        _unavailable(str(exc))
    return test_db


@pytest.fixture(scope="session")
def test_database(test_database_config: TestDatabase, dev_settings: Settings) -> TestDatabase:
    """The test database, freshly recreated, bootstrapped and migrated to head."""
    try:
        asyncio.run(recreate_and_bootstrap(test_database_config, dev_settings))
    except RolePasswordMismatchError as exc:
        pytest.fail(str(exc))
    except (OSError, TimeoutError) as exc:
        _unavailable(f"{type(exc).__name__}: cannot connect")
    command.upgrade(alembic_config(test_database_config.migrator_url), "head")
    return test_database_config


async def assert_connected_as_core_app(db: Database) -> None:
    """Fail unless ``db`` is the restricted application role (never a bypass)."""
    async with db.engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT current_user, session_user, r.rolsuper, r.rolbypassrls "
                    "FROM pg_catalog.pg_roles r WHERE r.rolname = current_user"
                )
            )
        ).one()
    assert row.current_user == APP_ROLE
    assert row.session_user == APP_ROLE
    assert row.rolsuper is False
    assert row.rolbypassrls is False


@pytest.fixture
async def app_db(test_database: TestDatabase) -> AsyncIterator[Database]:
    """A small pool connected as ``core_app`` to the test database."""
    db = Database(test_database.app_url, pool_size=2, max_overflow=0, application_name="core-tests")
    await assert_connected_as_core_app(db)
    yield db
    await db.dispose()


@pytest.fixture
async def single_connection_db(test_database: TestDatabase) -> AsyncIterator[Database]:
    """``core_app`` with a pool of exactly one connection, so sessions reuse it."""
    db = Database(test_database.app_url, pool_size=1, max_overflow=0, application_name="core-tests")
    await assert_connected_as_core_app(db)
    yield db
    await db.dispose()


@pytest.fixture
def migration_test_database(
    test_database_config: TestDatabase, dev_settings: Settings
) -> TestDatabase:
    """A second, empty (bootstrapped, unmigrated) database for migration tests."""
    base = test_database_config.name.removesuffix("_test")
    scratch = test_database_config.with_database(f"{base}_migrations_test")
    try:
        asyncio.run(recreate_and_bootstrap(scratch, dev_settings))
    except RolePasswordMismatchError as exc:
        pytest.fail(str(exc))
    except (OSError, TimeoutError) as exc:
        _unavailable(f"{type(exc).__name__}: cannot connect")
    return scratch
