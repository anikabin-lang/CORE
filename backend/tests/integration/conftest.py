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
import re
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import APP_ROLE, Settings, load_admin_settings, load_settings
from app.core.db import Database
from app.core.email import EmailMessage
from app.core.security import PasswordHashing
from app.core.tenancy import TenantContext, tenant_session
from app.main import create_app
from app.modules.identity.service import IdentityService
from app.modules.jobs import service as job_service
from tests.integration.authkit import CREATED_ORGS
from tests.integration.inferencekit import inference_settings, rig  # noqa: F401
from tests.integration.jobkit import drained  # noqa: F401
from tests.integration.mediakit import (  # noqa: F401 - shared fixtures
    media,
    media_api,
    media_bucket,
    media_settings,
    storage,
    two_orgs,
)
from tests.integration.rlskit import world  # noqa: F401 - shared fixture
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


# --------------------------------------------------------------- auth fixtures


class MemoryEmailSender:
    """Captures e-mails instead of sending them (tests only)."""

    def __init__(self) -> None:
        self.messages: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> None:
        self.messages.append(message)

    def last_token(self) -> str:
        body = self.messages[-1].body
        match = re.search(r"#token=([A-Za-z0-9_-]+)", body)
        assert match is not None, "no invitation link in the last e-mail"
        return match.group(1)


def auth_test_settings(test_db: TestDatabase, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "database_url": SecretStr(test_db.app_url.render_as_string(hide_password=False)),
        # Cheap Argon2id: allowed only because APP_ENV=test.
        "password_hash_time_cost": 1,
        "password_hash_memory_kib": 1024,
        "password_hash_parallelism": 1,
        "login_max_attempts_per_account": 3,
        "login_max_attempts_per_ip": 1000,
    } | overrides
    return Settings(_env_file=None, **values)


@pytest.fixture
def outbox() -> MemoryEmailSender:
    return MemoryEmailSender()


@pytest.fixture
def auth_settings(test_database: TestDatabase, clean_env: pytest.MonkeyPatch) -> Settings:
    return auth_test_settings(test_database)


@pytest.fixture
def api(auth_settings: Settings, outbox: MemoryEmailSender) -> Iterator[TestClient]:
    """The real app, connected as core_app to the test database."""
    with TestClient(
        create_app(auth_settings, email=outbox), raise_server_exceptions=False
    ) as client:
        yield client


@pytest.fixture
async def identity(app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender) -> Any:
    """The identity service on a core_app pool, for service-level (concurrency) tests."""
    return IdentityService(
        app_db, auth_settings, PasswordHashing.from_settings(auth_settings), outbox
    )


@pytest.fixture(autouse=True)
async def _cancel_leftover_jobs(request: pytest.FixtureRequest) -> AsyncIterator[None]:
    """Cancel the jobs a test leaves queued, backing off or running.

    Such jobs would otherwise become claimable in the middle of a later test
    (a backoff elapses, a 30 s lease lapses), and a worker there would take
    them. Only the organisations this test created are touched.
    """
    before = set(CREATED_ORGS)
    yield
    created = CREATED_ORGS - before
    if not created or "test_database" not in request.fixturenames:
        return
    test_db: TestDatabase = request.getfixturevalue("test_database")
    db = Database(test_db.app_url, pool_size=1, max_overflow=0, application_name="core-tests")
    try:
        for org in created:
            async with tenant_session(db, TenantContext(org)) as s:
                ids = (
                    (
                        await s.execute(
                            text("SELECT id FROM core.job WHERE status IN ('queued', 'running')")
                        )
                    )
                    .scalars()
                    .all()
                )
                for job_id in ids:
                    await job_service.cancel(s, org, job_id)
    finally:
        await db.dispose()
