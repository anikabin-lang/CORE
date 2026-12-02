"""Migration and bootstrap correctness, on a separate scratch test database.

These tests read catalogs and run Alembic as ``core_migrator``. The bootstrap
tests use the superuser test URL because creating roles requires it. Nothing
here is used to argue that ``core_app`` is restricted; that is ``test_rls.py``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import asyncpg
import pytest
from alembic import command

from app.admin.bootstrap import bootstrap_database
from app.core.config import APP_ROLE, JOB_CLAIMER_ROLE, MIGRATOR_ROLE
from tests.testdb import TestDatabase, alembic_config

pytestmark = pytest.mark.integration

IDENTITY_TABLES = {
    "organization",
    "user",
    "session",
    "membership",
    "invitation",
    "audit_event",
    "idempotency_key",
}

_SNAPSHOT_QUERIES = {
    "tables": """
        SELECT relname, relkind::text AS relkind, relrowsecurity, relforcerowsecurity,
               pg_catalog.pg_get_userbyid(relowner) AS owner
        FROM pg_catalog.pg_class
        WHERE relnamespace = 'core'::regnamespace ORDER BY relname""",
    "indexes": """
        SELECT indexname, indexdef FROM pg_catalog.pg_indexes
        WHERE schemaname = 'core' ORDER BY indexname""",
    "constraints": """
        SELECT conrelid::regclass::text AS tbl, conname, pg_catalog.pg_get_constraintdef(oid) AS def
        FROM pg_catalog.pg_constraint
        WHERE connamespace = 'core'::regnamespace ORDER BY 1, 2""",
    "policies": """
        SELECT tablename, policyname, cmd, roles::text[] AS roles, qual, with_check
        FROM pg_catalog.pg_policies WHERE schemaname = 'core' ORDER BY 1, 2""",
    "functions": """
        SELECT p.proname, pg_catalog.pg_get_functiondef(p.oid) AS def,
               coalesce(p.proacl::text[], '{}') AS acl
        FROM pg_catalog.pg_proc p WHERE p.pronamespace = 'core'::regnamespace ORDER BY 1""",
    "triggers": """
        SELECT tgrelid::regclass::text AS tbl, tgname FROM pg_catalog.pg_trigger
        WHERE NOT tgisinternal
          AND tgrelid IN (SELECT oid FROM pg_catalog.pg_class
                          WHERE relnamespace = 'core'::regnamespace)
        ORDER BY 1, 2""",
    "table_grants": """
        SELECT table_name, grantee, privilege_type FROM information_schema.role_table_grants
        WHERE table_schema = 'core' AND grantee <> 'core_migrator' ORDER BY 1, 2, 3""",
    "column_grants": """
        SELECT table_name, column_name, grantee, privilege_type
        FROM information_schema.column_privileges
        WHERE table_schema = 'core' AND grantee = 'core_app'
          AND (table_name, privilege_type) NOT IN (
            SELECT table_name, privilege_type FROM information_schema.role_table_grants
            WHERE table_schema = 'core' AND grantee = 'core_app')
        ORDER BY 1, 2, 3, 4""",
    "schema_usage": """
        SELECT has_schema_privilege('core_app', 'core', 'USAGE') AS app_usage""",
    "version": """
        SELECT version_num FROM core.alembic_version""",
}


async def _connect(url: Any) -> asyncpg.Connection:
    return await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
        timeout=5,
    )


async def _snapshot(db: TestDatabase) -> dict[str, list[tuple[Any, ...]]]:
    conn = await _connect(db.migrator_url)
    try:
        has_version_table = await conn.fetchval(
            "SELECT to_regclass('core.alembic_version') IS NOT NULL"
        )
        snap: dict[str, list[tuple[Any, ...]]] = {}
        for name, sql in _SNAPSHOT_QUERIES.items():
            if name == "version" and not has_version_table:
                snap[name] = []
                continue
            snap[name] = [tuple(r) for r in await conn.fetch(sql)]
        return snap
    finally:
        await conn.close()


def snapshot(db: TestDatabase) -> dict[str, list[tuple[Any, ...]]]:
    return asyncio.run(_snapshot(db))


async def _roles(db: TestDatabase) -> dict[str, tuple[bool, bool, bool]]:
    conn = await _connect(db.migrator_url)
    try:
        rows = await conn.fetch(
            "SELECT rolname, rolcanlogin, rolinherit, rolbypassrls FROM pg_catalog.pg_roles "
            "WHERE rolname = ANY($1::text[])",
            [APP_ROLE, MIGRATOR_ROLE, JOB_CLAIMER_ROLE],
        )
        return {r["rolname"]: (r["rolcanlogin"], r["rolinherit"], r["rolbypassrls"]) for r in rows}
    finally:
        await conn.close()


EXPECTED_ROLES = {
    MIGRATOR_ROLE: (True, True, True),
    APP_ROLE: (True, True, False),
    JOB_CLAIMER_ROLE: (False, False, False),
}


AUTH_TABLES = {"auth_event", "auth_throttle"}  # revision 0002
DOMAIN_TABLES = {  # revision 0003
    "site",
    "project",
    "building",
    "pre_demolition_survey",
    "incoming_load",
    "weighbridge_record",
    "inspection",
    "media_asset",
}
HEAD = "0003"


def _tables(snap: dict[str, list[tuple[Any, ...]]]) -> set[str]:
    return {row[0] for row in snap["tables"] if row[1] == "r"}


def test_upgrade_downgrade_upgrade_cycle(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    cfg = alembic_config(db.migrator_url)

    empty = snapshot(db)
    assert empty["tables"] == []
    assert empty["schema_usage"] == [(False,)]

    # Revision 0001 alone.
    command.upgrade(cfg, "0001")
    at_0001 = snapshot(db)
    assert _tables(at_0001) == IDENTITY_TABLES | {"alembic_version"}
    assert at_0001["version"] == [("0001",)]
    assert at_0001["schema_usage"] == [(True,)]
    assert {row[0] for row in at_0001["policies"]} == IDENTITY_TABLES - {"user", "session"}
    assert {row[0] for row in at_0001["functions"]} == {
        "current_org_id",
        "current_user_id",
        "reject_append_only_change",
    }

    # Revision 0002.
    command.upgrade(cfg, "0002")
    at_0002 = snapshot(db)
    assert _tables(at_0002) == IDENTITY_TABLES | AUTH_TABLES | {"alembic_version"}
    assert ("invitation", "invitation_by_token") in {(r[0], r[1]) for r in at_0002["policies"]}
    assert "current_invitation_token_hash" in {row[0] for row in at_0002["functions"]}

    # Head.
    command.upgrade(cfg, "head")
    first = snapshot(db)
    assert _tables(first) == IDENTITY_TABLES | AUTH_TABLES | DOMAIN_TABLES | {"alembic_version"}
    assert first["version"] == [(HEAD,)]
    assert {row[0] for row in first["policies"]} >= DOMAIN_TABLES
    assert "media_asset_requires_open_inspection" in {row[0] for row in first["functions"]}
    assert first["triggers"]
    assert first["indexes"]

    # Downgrade one revision at a time: exactly the earlier catalogs again.
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0002
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0001

    # Downgrade to base: everything the revisions created is gone.
    command.downgrade(cfg, "base")
    down = snapshot(db)
    assert {row[0] for row in down["tables"]} == {"alembic_version", "alembic_version_pkc"}
    for key in ("policies", "functions", "triggers", "table_grants", "column_grants"):
        assert down[key] == [], key
    assert [i for i in down["indexes"] if i[0] != "alembic_version_pkc"] == []
    assert down["schema_usage"] == [(False,)]
    assert down["version"] == []
    # Roles and the schema belong to the bootstrap and survive a downgrade.
    assert asyncio.run(_roles(db)) == EXPECTED_ROLES

    # Upgrade again: identical catalog.
    command.upgrade(cfg, "head")
    assert snapshot(db) == first

    # Repeated upgrade is a no-op.
    command.upgrade(cfg, "head")
    assert snapshot(db) == first


def test_migrations_refuse_a_superuser(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    with pytest.raises(RuntimeError, match="superuser"):
        command.upgrade(alembic_config(db.admin_url), "head")
    assert snapshot(db)["tables"] == []


def test_migrations_refuse_core_app(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    with pytest.raises(RuntimeError, match="core_app"):
        command.upgrade(alembic_config(db.app_url), "head")
    assert snapshot(db)["tables"] == []


async def _bootstrap_again(db: TestDatabase, drift: str | None = None) -> None:
    conn = await _connect(db.admin_url)
    try:
        if drift:
            await conn.execute(drift)
        # Existing roles: a plain bootstrap needs no passwords at all.
        await bootstrap_database(conn, database=db.name)
    finally:
        # Never leave a drifted role behind, even if the bootstrap failed.
        await conn.execute(f'ALTER ROLE "{JOB_CLAIMER_ROLE}" NOLOGIN NOINHERIT')
        await conn.close()


def test_bootstrap_is_idempotent_and_corrects_drift(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    asyncio.run(_bootstrap_again(db))
    asyncio.run(_bootstrap_again(db, drift=f'ALTER ROLE "{JOB_CLAIMER_ROLE}" LOGIN INHERIT'))
    assert asyncio.run(_roles(db)) == EXPECTED_ROLES
    # The passwords it set (as SCRAM verifiers) work: both login roles can connect.
    for url in (db.app_url, db.migrator_url):
        assert asyncio.run(_current_user(url)) == url.username


async def _current_user(url: Any) -> str:
    conn = await _connect(url)
    try:
        return str(await conn.fetchval("SELECT current_user"))
    finally:
        await conn.close()


async def _bootstrap_as(db: TestDatabase) -> None:
    conn = await _connect(db.migrator_url)
    try:
        await bootstrap_database(
            conn, database=db.name, app_password="x" * 32, migrator_password="y" * 32
        )
    finally:
        await conn.close()


def test_bootstrap_refuses_a_non_superuser(migration_test_database: TestDatabase) -> None:
    with pytest.raises(PermissionError):
        asyncio.run(_bootstrap_as(migration_test_database))
