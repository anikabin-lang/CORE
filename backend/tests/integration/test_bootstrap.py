"""Role bootstrap: attributes are reconciled, passwords are never rotated implicitly.

Roles are cluster-wide, shared by the development and test databases. These
tests therefore never change ``core_app`` or ``core_migrator``: password
behaviour is exercised on a throwaway probe role that each test drops, and the
shared roles are only *read* (their stored SCRAM verifiers must not change).
Creating roles needs a superuser, so this module uses the admin test URL.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest

from app.admin.bootstrap import RoleAction, bootstrap_database, ensure_role
from app.core.config import APP_ROLE, JOB_CLAIMER_ROLE, MIGRATOR_ROLE
from tests.testdb import TestDatabase

pytestmark = pytest.mark.integration

PROBE = "core_bootstrap_probe_test"
PROBE_ATTRS = "LOGIN NOINHERIT NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"


async def _connect(url: Any, **overrides: Any) -> asyncpg.Connection:
    params: dict[str, Any] = {
        "host": url.host,
        "port": url.port,
        "user": url.username,
        "password": url.password,
        "database": url.database,
        "timeout": 5,
    } | overrides
    return await asyncpg.connect(**params)


async def _verifiers(admin: asyncpg.Connection) -> dict[str, str]:
    rows = await admin.fetch(
        "SELECT rolname, rolpassword FROM pg_catalog.pg_authid WHERE rolname = ANY($1::text[])",
        [APP_ROLE, MIGRATOR_ROLE],
    )
    return {r["rolname"]: r["rolpassword"] for r in rows}


async def _can_login(db: TestDatabase, password: str) -> bool:
    try:
        conn = await _connect(db.admin_url, user=PROBE, password=password)
    except asyncpg.InvalidPasswordError:
        return False
    await conn.close()
    return True


@pytest.fixture
async def admin(migration_test_database: TestDatabase) -> AsyncIterator[asyncpg.Connection]:
    conn = await _connect(migration_test_database.admin_url)
    await conn.execute(f'DROP ROLE IF EXISTS "{PROBE}"')
    try:
        yield conn
    finally:
        if await conn.fetchval("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = $1", PROBE):
            await conn.execute(f'DROP OWNED BY "{PROBE}"')  # its CONNECT grant
            await conn.execute(f'DROP ROLE "{PROBE}"')
        await conn.close()


async def _ensure(
    admin: asyncpg.Connection, password: str | None, *, rotate: bool = False
) -> RoleAction:
    action = await ensure_role(admin, PROBE, PROBE_ATTRS, password=password, rotate_password=rotate)
    database = await admin.fetchval("SELECT current_database()")
    await admin.execute(f'GRANT CONNECT ON DATABASE "{database}" TO "{PROBE}"')
    return action


async def test_creates_role_with_password(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> None:
    assert await _ensure(admin, "first-password-123") == RoleAction.CREATED
    assert await _can_login(migration_test_database, "first-password-123")


async def test_existing_password_is_kept_without_explicit_rotation(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> None:
    await _ensure(admin, "first-password-123")
    assert await _ensure(admin, "second-password-456") == RoleAction.UNCHANGED
    assert await _ensure(admin, None) == RoleAction.UNCHANGED
    assert await _can_login(migration_test_database, "first-password-123")
    assert not await _can_login(migration_test_database, "second-password-456")


async def test_explicit_rotation_changes_the_password(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> None:
    await _ensure(admin, "first-password-123")
    assert await _ensure(admin, "second-password-456", rotate=True) == RoleAction.PASSWORD_ROTATED
    assert await _can_login(migration_test_database, "second-password-456")
    assert not await _can_login(migration_test_database, "first-password-123")


async def test_role_without_password_gets_one(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> None:
    await _ensure(admin, "first-password-123")
    await admin.execute(f'ALTER ROLE "{PROBE}" PASSWORD NULL')
    assert await _ensure(admin, "second-password-456") == RoleAction.PASSWORD_SET
    assert await _can_login(migration_test_database, "second-password-456")


@pytest.mark.parametrize(
    ("setup", "rotate"),
    [(False, False), (True, True)],
    ids=["create-without-password", "rotate-without-password"],
)
async def test_password_required_when_it_would_be_set(
    admin: asyncpg.Connection, setup: bool, rotate: bool
) -> None:
    if setup:
        await _ensure(admin, "first-password-123")
    with pytest.raises(ValueError, match="password is required"):
        await ensure_role(admin, PROBE, PROBE_ATTRS, password=None, rotate_password=rotate)


async def test_plain_bootstrap_leaves_shared_role_passwords_untouched(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> None:
    before = await _verifiers(admin)
    # Even when handed (possibly different) passwords, a plain run must not use them.
    actions = await bootstrap_database(
        admin,
        database=migration_test_database.name,
        app_password="a-different-app-password",
        migrator_password="a-different-migrator-password",
    )
    assert await _verifiers(admin) == before
    assert actions == {
        MIGRATOR_ROLE: RoleAction.UNCHANGED,
        APP_ROLE: RoleAction.UNCHANGED,
        JOB_CLAIMER_ROLE: RoleAction.UNCHANGED,
    }


MANAGED = "core_bootstrap_managed_admin_test"


@pytest.fixture
async def managed(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> AsyncIterator[asyncpg.Connection]:
    """A role like a managed host's admin (Supabase ``postgres``): no superuser, but it can
    create roles and bypass RLS (D-052)."""
    await admin.execute(f'DROP ROLE IF EXISTS "{MANAGED}"')
    await admin.execute(
        f"CREATE ROLE \"{MANAGED}\" LOGIN PASSWORD 'managed-admin-pw-123' CREATEROLE BYPASSRLS"
    )
    await admin.execute(
        f'GRANT CONNECT ON DATABASE "{migration_test_database.name}" TO "{MANAGED}"'
    )
    conn = await _connect(
        migration_test_database.admin_url, user=MANAGED, password="managed-admin-pw-123"
    )
    try:
        yield conn
    finally:
        await conn.close()
        await admin.execute(f'DROP OWNED BY "{MANAGED}"')
        await admin.execute(f'DROP ROLE IF EXISTS "{PROBE}"')
        await admin.execute(f'DROP ROLE IF EXISTS "{MANAGED}"')


async def test_a_non_superuser_with_createrole_and_bypassrls_can_manage_roles(
    managed: asyncpg.Connection,
) -> None:
    created = await ensure_role(managed, PROBE, PROBE_ATTRS, password="probe-pw-123")
    assert created is RoleAction.CREATED
    # The second run re-asserts attributes without naming SUPERUSER or REPLICATION.
    assert await ensure_role(managed, PROBE, PROBE_ATTRS, password="probe-pw-123") is (
        RoleAction.UNCHANGED
    )
    flags = await managed.fetchrow(
        "SELECT rolsuper, rolreplication, rolbypassrls FROM pg_catalog.pg_roles WHERE rolname = $1",
        PROBE,
    )
    assert tuple(flags) == (False, False, False)


async def test_bootstrap_refuses_a_role_that_cannot_bypass_rls(
    admin: asyncpg.Connection, migration_test_database: TestDatabase
) -> None:
    await admin.execute(f'DROP ROLE IF EXISTS "{MANAGED}"')
    await admin.execute(
        f"CREATE ROLE \"{MANAGED}\" LOGIN PASSWORD 'managed-admin-pw-123' CREATEROLE"
    )
    await admin.execute(
        f'GRANT CONNECT ON DATABASE "{migration_test_database.name}" TO "{MANAGED}"'
    )
    conn = await _connect(
        migration_test_database.admin_url, user=MANAGED, password="managed-admin-pw-123"
    )
    try:
        with pytest.raises(PermissionError):
            await bootstrap_database(
                conn,
                database=migration_test_database.name,
                app_password="x" * 32,
                migrator_password="y" * 32,
            )
    finally:
        await conn.close()
        await admin.execute(f'DROP OWNED BY "{MANAGED}"')
        await admin.execute(f'DROP ROLE IF EXISTS "{MANAGED}"')
