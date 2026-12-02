"""Tenant isolation, enforced by PostgreSQL, tested as the restricted ``core_app`` role.

Every connection here is ``core_app`` on the dedicated test database: the
``app_db`` fixture asserts ``current_user``/``session_user`` and that the role
is neither a superuser nor BYPASSRLS before any test runs. No superuser
connection is used to prove anything in this module. Data is created through
``core_app`` too, inside the tenant context it belongs to.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import APP_ROLE, JOB_CLAIMER_ROLE, MIGRATOR_ROLE
from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session

pytestmark = pytest.mark.integration

TENANT_TABLES = ["organization", "membership", "invitation", "audit_event", "idempotency_key"]
GLOBAL_TABLES = ["user", "session", "auth_event", "auth_throttle"]
INSUFFICIENT_PRIVILEGE = "42501"
FOREIGN_KEY_VIOLATION = "23503"
CHECK_VIOLATION = "23514"
INVALID_TEXT = "22P02"


def sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


@asynccontextmanager
async def plain_session(db: Database) -> AsyncIterator[AsyncSession]:
    """A transaction with **no** tenant context."""
    async with db.sessionmaker() as session, session.begin():
        yield session


@asynccontextmanager
async def user_only_session(db: Database, user_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    """Only ``app.user_id`` set (the ``/me`` case); no organisation."""
    async with db.sessionmaker() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.user_id', :u, true)"), {"u": str(user_id)}
        )
        yield session


async def expect_error(
    db: Database,
    sql: str,
    params: dict[str, Any] | None = None,
    *,
    code: str,
    ctx: TenantContext | None = None,
    setup: tuple[str, ...] = (),
) -> None:
    """Run ``setup`` then ``sql`` in one transaction; require PostgreSQL error ``code``."""

    async def run() -> None:
        session_cm = plain_session(db) if ctx is None else tenant_session(db, ctx)
        async with session_cm as s:
            for statement in setup:
                await s.execute(text(statement))
            await s.execute(text(sql), params or {})

    with pytest.raises(DBAPIError) as info:
        await run()
    assert sqlstate(info.value) == code, f"{sql!r}: expected {code}, got {sqlstate(info.value)}"


# --------------------------------------------------------------------------- data


@dataclass(frozen=True)
class Tenant:
    org: uuid.UUID
    membership: uuid.UUID  # of `member`
    member: uuid.UUID
    invitation: uuid.UUID
    audit_event: uuid.UUID
    idempotency_key: uuid.UUID


@dataclass(frozen=True)
class World:
    a: Tenant
    b: Tenant
    shared_user: uuid.UUID  # active member of both A and B
    shared_in_a: uuid.UUID  # shared_user's membership in A
    shared_in_b: uuid.UUID
    invited_user: uuid.UUID  # invited (not active) to A
    invited_in_a: uuid.UUID


def _tail(u: uuid.UUID) -> str:
    return u.hex[-12:]


async def create_user(db: Database, label: str) -> uuid.UUID:
    user_id = uuid.uuid7()
    async with plain_session(db) as s:
        await s.execute(
            text('INSERT INTO core."user" (id, email, display_name) VALUES (:id, :email, :name)'),
            {"id": user_id, "email": f"{label}-{_tail(user_id)}@example.test", "name": label},
        )
    return user_id


async def create_membership(
    s: AsyncSession, org: uuid.UUID, user: uuid.UUID, status: str = "active"
) -> uuid.UUID:
    membership_id = uuid.uuid7()
    await s.execute(
        text(
            "INSERT INTO core.membership (id, organization_id, user_id, role, status) "
            "VALUES (:id, :org, :user, 'operator', :status)"
        ),
        {"id": membership_id, "org": org, "user": user, "status": status},
    )
    return membership_id


async def create_tenant(db: Database, label: str, extra_members: list[uuid.UUID]) -> Tenant:
    org = uuid.uuid7()
    member = await create_user(db, f"{label}-member")
    async with tenant_session(db, TenantContext(org, member)) as s:
        await s.execute(
            text(
                "INSERT INTO core.organization (id, name, slug, kind) "
                "VALUES (:id, :name, :slug, 'recovery_facility')"
            ),
            {"id": org, "name": f"Test org {label}", "slug": f"test-{label}-{_tail(org)}"},
        )
        membership = await create_membership(s, org, member)
        for user in extra_members:
            await create_membership(s, org, user)
        invitation = uuid.uuid7()
        await s.execute(
            text(
                "INSERT INTO core.invitation (id, organization_id, membership_id, email, "
                "token_hash, invited_by, expires_at) VALUES (:id, :org, :m, :email, :tok, "
                ":by, now() + interval '7 days')"
            ),
            {
                "id": invitation,
                "org": org,
                "m": membership,
                "email": f"invitee-{_tail(invitation)}@example.test",
                "tok": uuid.uuid4().bytes * 2,
                "by": member,
            },
        )
        audit = uuid.uuid7()
        await s.execute(
            text(
                "INSERT INTO core.audit_event (id, organization_id, actor_user_id, action, "
                "entity_type, entity_id) VALUES (:id, :org, :actor, 'membership.created', "
                "'membership', :m)"
            ),
            {"id": audit, "org": org, "actor": member, "m": membership},
        )
        idem = uuid.uuid7()
        await s.execute(
            text(
                "INSERT INTO core.idempotency_key (id, organization_id, user_id, key, "
                "request_hash) VALUES (:id, :org, :user, :key, :hash)"
            ),
            {
                "id": idem,
                "org": org,
                "user": member,
                "key": f"k-{_tail(idem)}",
                "hash": uuid.uuid4().bytes * 2,
            },
        )
    return Tenant(org, membership, member, invitation, audit, idem)


@pytest.fixture
async def world(app_db: Database) -> World:
    shared = await create_user(app_db, "shared")
    a = await create_tenant(app_db, "a", [shared])
    b = await create_tenant(app_db, "b", [shared])
    invited = await create_user(app_db, "invited")
    async with tenant_session(app_db, TenantContext(a.org)) as s:
        invited_in_a = await create_membership(s, a.org, invited, status="invited")
    async with tenant_session(app_db, TenantContext(a.org)) as s:
        shared_in_a = (
            await s.execute(
                text("SELECT id FROM core.membership WHERE organization_id = :o AND user_id = :u"),
                {"o": a.org, "u": shared},
            )
        ).scalar_one()
    async with tenant_session(app_db, TenantContext(b.org)) as s:
        shared_in_b = (
            await s.execute(
                text("SELECT id FROM core.membership WHERE organization_id = :o AND user_id = :u"),
                {"o": b.org, "u": shared},
            )
        ).scalar_one()
    return World(a, b, shared, shared_in_a, shared_in_b, invited, invited_in_a)


def _org_column(table: str) -> str:
    return "id" if table == "organization" else "organization_id"


# --------------------------------------------------------------- fail closed


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_no_tenant_context_returns_no_rows(
    app_db: Database, world: World, table: str
) -> None:
    async with plain_session(app_db) as s:
        assert (await s.execute(text(f"SELECT count(*) FROM core.{table}"))).scalar_one() == 0


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_empty_tenant_context_returns_no_rows(
    app_db: Database, world: World, table: str
) -> None:
    async with plain_session(app_db) as s:
        await s.execute(text("SELECT set_config('app.org_id', '', true)"))
        assert (await s.execute(text(f"SELECT count(*) FROM core.{table}"))).scalar_one() == 0


async def test_malformed_tenant_context_is_an_error(app_db: Database, world: World) -> None:
    await expect_error(
        app_db,
        "SELECT count(*) FROM core.membership",
        code=INVALID_TEXT,
        setup=("SELECT set_config('app.org_id', 'not-a-uuid', true)",),
    )


async def test_tenant_context_does_not_survive_the_transaction(
    single_connection_db: Database, world: World
) -> None:
    db = single_connection_db
    async with tenant_session(db, TenantContext(world.a.org)) as s:
        pid = (await s.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        assert (await s.execute(text("SELECT count(*) FROM core.membership"))).scalar_one() > 0
    async with plain_session(db) as s:
        assert (await s.execute(text("SELECT pg_backend_pid()"))).scalar_one() == pid
        assert (await s.execute(text("SELECT count(*) FROM core.membership"))).scalar_one() == 0


# ------------------------------------------------------------- cross-tenant reads


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_tenant_sees_only_its_own_rows(app_db: Database, world: World, table: str) -> None:
    col = _org_column(table)
    async with tenant_session(app_db, TenantContext(world.a.org)) as s:
        orgs = set((await s.execute(text(f"SELECT {col} FROM core.{table}"))).scalars())
    assert orgs == {world.a.org}


@pytest.mark.parametrize(
    ("table", "attr"),
    [
        ("organization", "org"),
        ("membership", "membership"),
        ("invitation", "invitation"),
        ("audit_event", "audit_event"),
        ("idempotency_key", "idempotency_key"),
    ],
)
async def test_other_tenants_row_is_invisible_by_id(
    app_db: Database, world: World, table: str, attr: str
) -> None:
    target = getattr(world.b, attr)
    async with tenant_session(app_db, TenantContext(world.a.org)) as s:
        found = (
            await s.execute(
                text(f"SELECT count(*) FROM core.{table} WHERE id = :id"), {"id": target}
            )
        ).scalar_one()
    assert found == 0


# ------------------------------------------------------------ cross-tenant writes


@pytest.mark.parametrize(
    ("sql", "attr"),
    [
        ("UPDATE core.organization SET name = 'hijacked' WHERE id = :id", "org"),
        ("UPDATE core.membership SET role = 'org_admin' WHERE id = :id", "membership"),
        ("UPDATE core.invitation SET revoked_at = now() WHERE id = :id", "invitation"),
        ("UPDATE core.idempotency_key SET response_status = 200 WHERE id = :id", "idempotency_key"),
        ("DELETE FROM core.idempotency_key WHERE id = :id", "idempotency_key"),
    ],
)
async def test_cannot_modify_other_tenants_rows(
    app_db: Database, world: World, sql: str, attr: str
) -> None:
    async with tenant_session(app_db, TenantContext(world.a.org)) as s:
        result = await s.execute(text(sql), {"id": getattr(world.b, attr)})
        assert result.rowcount == 0  # type: ignore[attr-defined]
    async with tenant_session(app_db, TenantContext(world.b.org)) as s:
        org_name = (
            await s.execute(
                text("SELECT name FROM core.organization WHERE id = :id"), {"id": world.b.org}
            )
        ).scalar_one()
        role = (
            await s.execute(
                text("SELECT role FROM core.membership WHERE id = :id"), {"id": world.b.membership}
            )
        ).scalar_one()
        keys = (
            await s.execute(
                text(
                    "SELECT count(*) FROM core.idempotency_key WHERE id = :id AND "
                    "response_status IS NULL"
                ),
                {"id": world.b.idempotency_key},
            )
        ).scalar_one()
    assert org_name == "Test org b"
    assert role == "operator"
    assert keys == 1


async def test_cannot_insert_rows_for_another_tenant(app_db: Database, world: World) -> None:
    ctx = TenantContext(world.a.org)
    other_user = await create_user(app_db, "x")
    await expect_error(
        app_db,
        "INSERT INTO core.membership (organization_id, user_id, role) VALUES (:o, :u, 'viewer')",
        {"o": world.b.org, "u": other_user},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx,
    )
    await expect_error(
        app_db,
        "INSERT INTO core.audit_event (organization_id, action, entity_type) "
        "VALUES (:o, 'x.created', 'x')",
        {"o": world.b.org},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx,
    )
    await expect_error(
        app_db,
        "INSERT INTO core.idempotency_key (organization_id, user_id, key, request_hash) "
        "VALUES (:o, :u, 'k', :h)",
        {"o": world.b.org, "u": world.b.member, "h": bytes(32)},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx,
    )
    await expect_error(
        app_db,
        "INSERT INTO core.organization (id, name, slug, kind) "
        "VALUES (:id, 'Other', :slug, 'other')",
        {"id": uuid.uuid7(), "slug": f"other-{uuid.uuid4().hex[:12]}"},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx,
    )


async def test_cannot_move_a_row_into_another_tenant(app_db: Database, world: World) -> None:
    await expect_error(
        app_db,
        "UPDATE core.audit_event SET organization_id = :b WHERE id = :id",
        {"b": world.b.org, "id": world.a.audit_event},
        code=INSUFFICIENT_PRIVILEGE,  # no UPDATE privilege at all on audit_event
        ctx=TenantContext(world.a.org),
    )
    await expect_error(
        app_db,
        "UPDATE core.invitation SET organization_id = :b WHERE id = :id",
        {"b": world.b.org, "id": world.a.invitation},
        code=INSUFFICIENT_PRIVILEGE,  # WITH CHECK rejects the new row
        ctx=TenantContext(world.a.org),
    )


async def test_composite_foreign_keys_reject_cross_tenant_parents(
    app_db: Database, world: World
) -> None:
    ctx = TenantContext(world.a.org)
    # An invitation of A pointing at B's membership.
    await expect_error(
        app_db,
        "INSERT INTO core.invitation (organization_id, membership_id, email, token_hash, "
        "invited_by, expires_at) VALUES (:a, :m, 'x@example.test', :t, :by, "
        "now() + interval '1 day')",
        {
            "a": world.a.org,
            "m": world.b.membership,
            "t": uuid.uuid4().bytes * 2,
            "by": world.a.member,
        },
        code=FOREIGN_KEY_VIOLATION,
        ctx=ctx,
    )
    # An idempotency key of A for a user who is a member of B only.
    await expect_error(
        app_db,
        "INSERT INTO core.idempotency_key (organization_id, user_id, key, request_hash) "
        "VALUES (:a, :u, 'cross', :h)",
        {"a": world.a.org, "u": world.b.member, "h": bytes(32)},
        code=FOREIGN_KEY_VIOLATION,
        ctx=ctx,
    )


# ----------------------------------------------------- bypass attempts by core_app


async def test_row_security_off_is_refused(app_db: Database, world: World) -> None:
    # With row_security off, a query that RLS would filter raises instead.
    await expect_error(
        app_db,
        "SELECT count(*) FROM core.membership",
        code=INSUFFICIENT_PRIVILEGE,
        setup=("SET LOCAL row_security = off",),
    )


@pytest.mark.parametrize(
    "sql",
    [
        f"SET ROLE {MIGRATOR_ROLE}",
        f"SET ROLE {JOB_CLAIMER_ROLE}",
        "SET ROLE pg_read_all_data",
        f"SET SESSION AUTHORIZATION {MIGRATOR_ROLE}",
    ],
)
async def test_cannot_assume_another_role(app_db: Database, sql: str) -> None:
    await expect_error(app_db, sql, code=INSUFFICIENT_PRIVILEGE)


@pytest.mark.parametrize(
    "sql",
    [
        "ALTER TABLE core.membership DISABLE ROW LEVEL SECURITY",
        "ALTER TABLE core.membership NO FORCE ROW LEVEL SECURITY",
        "DROP POLICY membership_select ON core.membership",
        "CREATE POLICY open_all ON core.membership TO core_app USING (true)",
        "ALTER TABLE core.organization OWNER TO core_app",
        "CREATE TABLE core.intruder (id int)",
        "CREATE TABLE public.intruder (id int)",
        "CREATE FUNCTION core.intruder() RETURNS int LANGUAGE sql RETURN 1",
        "ALTER ROLE core_app BYPASSRLS",
        "GRANT core_migrator TO core_app",
        "ALTER TABLE core.audit_event DISABLE TRIGGER audit_event_append_only",
    ],
)
async def test_cannot_change_schema_policies_or_privileges(app_db: Database, sql: str) -> None:
    await expect_error(app_db, sql, code=INSUFFICIENT_PRIVILEGE)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE core.audit_event SET action = 'tampered.event' WHERE id = :id",
        "DELETE FROM core.audit_event WHERE id = :id",
        "TRUNCATE core.audit_event",
    ],
)
async def test_audit_events_are_append_only(app_db: Database, world: World, sql: str) -> None:
    await expect_error(
        app_db,
        sql,
        {"id": world.a.audit_event},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=TenantContext(world.a.org),
    )


@pytest.mark.parametrize(
    ("table", "attr"),
    [("organization", "org"), ("membership", "membership"), ("invitation", "invitation")],
)
async def test_archivable_tables_cannot_be_deleted_from(
    app_db: Database, world: World, table: str, attr: str
) -> None:
    await expect_error(
        app_db,
        f"DELETE FROM core.{table} WHERE id = :id",
        {"id": getattr(world.a, attr)},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=TenantContext(world.a.org),
    )


async def test_alembic_version_is_not_readable(app_db: Database) -> None:
    await expect_error(app_db, "SELECT * FROM core.alembic_version", code=INSUFFICIENT_PRIVILEGE)


# ------------------------------------------------------------------ global tables


async def test_users_are_global_but_platform_admin_is_not_writable(app_db: Database) -> None:
    user = await create_user(app_db, "global")
    async with plain_session(app_db) as s:  # no tenant context needed
        found = (
            await s.execute(text('SELECT count(*) FROM core."user" WHERE id = :id'), {"id": user})
        ).scalar_one()
        await s.execute(
            text("UPDATE core.\"user\" SET display_name = 'Renamed' WHERE id = :id"), {"id": user}
        )
    assert found == 1
    await expect_error(
        app_db,
        'UPDATE core."user" SET is_platform_admin = true WHERE id = :id',
        {"id": user},
        code=INSUFFICIENT_PRIVILEGE,
    )
    await expect_error(
        app_db,
        'INSERT INTO core."user" (email, display_name, is_platform_admin) '
        "VALUES ('admin-attempt@example.test', 'x', true)",
        code=INSUFFICIENT_PRIVILEGE,
    )
    await expect_error(
        app_db,
        'DELETE FROM core."user" WHERE id = :id',
        {"id": user},
        code=INSUFFICIENT_PRIVILEGE,
    )


async def test_user_email_must_be_normalized(app_db: Database) -> None:
    await expect_error(
        app_db,
        "INSERT INTO core.\"user\" (email, display_name) VALUES ('Mixed@Example.test', 'x')",
        code=CHECK_VIOLATION,
    )


async def test_sessions_are_global(app_db: Database) -> None:
    user = await create_user(app_db, "sess")
    async with plain_session(app_db) as s:
        await s.execute(
            text(
                "INSERT INTO core.session (user_id, token_hash, expires_at, ip, user_agent) "
                "VALUES (:u, :t, now() + interval '12 hours', '127.0.0.1', 'pytest')"
            ),
            {"u": user, "t": uuid.uuid4().bytes * 2},
        )
        count = (
            await s.execute(
                text("SELECT count(*) FROM core.session WHERE user_id = :u"), {"u": user}
            )
        ).scalar_one()
        await s.execute(text("DELETE FROM core.session WHERE user_id = :u"), {"u": user})
    assert count == 1


# ---------------------------------------------------- membership via app.user_id


async def test_user_sees_own_memberships_across_orgs_without_org_context(
    app_db: Database, world: World
) -> None:
    async with user_only_session(app_db, world.shared_user) as s:
        memberships = set((await s.execute(text("SELECT id FROM core.membership"))).scalars())
        orgs = set((await s.execute(text("SELECT id FROM core.organization"))).scalars())
        others = (await s.execute(text("SELECT count(*) FROM core.invitation"))).scalar_one()
    assert memberships == {world.shared_in_a, world.shared_in_b}
    assert orgs == {world.a.org, world.b.org}
    assert others == 0


async def test_own_membership_is_visible_but_not_writable_without_org_context(
    app_db: Database, world: World
) -> None:
    async with user_only_session(app_db, world.shared_user) as s:
        result = await s.execute(
            text("UPDATE core.membership SET role = 'org_admin' WHERE user_id = :u"),
            {"u": world.shared_user},
        )
        assert result.rowcount == 0  # type: ignore[attr-defined]


async def test_invited_user_does_not_see_the_organization(app_db: Database, world: World) -> None:
    async with user_only_session(app_db, world.invited_user) as s:
        memberships = set((await s.execute(text("SELECT id FROM core.membership"))).scalars())
        orgs = (await s.execute(text("SELECT count(*) FROM core.organization"))).scalar_one()
    assert memberships == {world.invited_in_a}
    assert orgs == 0


# ---------------------------------------------------------------- catalog checks


async def _rows(db: Database, sql: str) -> list[Any]:
    async with plain_session(db) as s:
        return list((await s.execute(text(sql))).all())


async def test_tables_have_rls_enabled_and_forced(app_db: Database) -> None:
    rows = await _rows(
        app_db,
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_catalog.pg_class "
        "WHERE relnamespace = 'core'::regnamespace AND relkind = 'r' "
        "AND relname <> 'alembic_version'",
    )
    flags = {r.relname: (r.relrowsecurity, r.relforcerowsecurity) for r in rows}
    assert set(flags) == set(TENANT_TABLES) | set(GLOBAL_TABLES)
    for table in TENANT_TABLES:
        assert flags[table] == (True, True), table
    for table in GLOBAL_TABLES:
        assert flags[table] == (False, False), table


async def test_policies_apply_to_core_app_only(app_db: Database) -> None:
    rows = await _rows(
        app_db,
        "SELECT tablename, policyname, roles FROM pg_catalog.pg_policies WHERE schemaname = 'core'",
    )
    assert {r.tablename for r in rows} == set(TENANT_TABLES)
    for r in rows:
        assert list(r.roles) == [APP_ROLE], (r.tablename, r.policyname)


async def test_ownership(app_db: Database) -> None:
    owners = await _rows(
        app_db,
        "SELECT DISTINCT pg_catalog.pg_get_userbyid(relowner) AS owner FROM pg_catalog.pg_class "
        "WHERE relnamespace = 'core'::regnamespace",
    )
    assert [r.owner for r in owners] == [MIGRATOR_ROLE]
    schema_owner = await _rows(
        app_db,
        "SELECT pg_catalog.pg_get_userbyid(nspowner) AS owner FROM pg_catalog.pg_namespace "
        "WHERE nspname = 'core'",
    )
    assert schema_owner[0].owner == MIGRATOR_ROLE
    owned_by_app = await _rows(
        app_db,
        "SELECT (SELECT count(*) FROM pg_catalog.pg_class WHERE relowner = r.oid) "
        "     + (SELECT count(*) FROM pg_catalog.pg_proc WHERE proowner = r.oid) "
        "     + (SELECT count(*) FROM pg_catalog.pg_namespace WHERE nspowner = r.oid) AS n "
        "FROM pg_catalog.pg_roles r WHERE r.rolname = current_user",
    )
    assert owned_by_app[0].n == 0


async def test_role_attributes_and_memberships(app_db: Database) -> None:
    rows = await _rows(
        app_db,
        "SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, "
        "rolreplication, rolbypassrls FROM pg_catalog.pg_roles "
        "WHERE rolname IN ('core_app', 'core_migrator', 'core_job_claimer')",
    )
    roles = {r.rolname: r for r in rows}
    assert set(roles) == {APP_ROLE, MIGRATOR_ROLE, JOB_CLAIMER_ROLE}
    for r in roles.values():
        assert (r.rolsuper, r.rolcreaterole, r.rolcreatedb, r.rolreplication) == (
            False,
            False,
            False,
            False,
        )
    # (LOGIN, INHERIT, BYPASSRLS)
    attrs = {name: (r.rolcanlogin, r.rolinherit, r.rolbypassrls) for name, r in roles.items()}
    assert attrs == {
        APP_ROLE: (True, True, False),
        MIGRATOR_ROLE: (True, True, True),
        JOB_CLAIMER_ROLE: (False, False, False),
    }
    memberships = await _rows(
        app_db,
        "SELECT pg_catalog.pg_get_userbyid(roleid) AS granted FROM pg_catalog.pg_auth_members "
        "WHERE member = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user)",
    )
    assert memberships == []


EXPECTED_TABLE_PRIVILEGES = {
    "organization": {"SELECT", "INSERT", "UPDATE"},
    "user": {"SELECT"},  # plus column-level INSERT/UPDATE, checked below
    "session": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "membership": {"SELECT", "INSERT", "UPDATE"},
    "invitation": {"SELECT", "INSERT", "UPDATE"},
    "audit_event": {"SELECT", "INSERT"},
    "idempotency_key": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "auth_event": {"INSERT"},  # append-only, not readable by the app
    "auth_throttle": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "alembic_version": set(),
}
ALL_PRIVILEGES = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"]


async def test_core_app_has_exactly_the_expected_table_privileges(app_db: Database) -> None:
    async with plain_session(app_db) as s:
        for table, expected in EXPECTED_TABLE_PRIVILEGES.items():
            granted = set()
            for privilege in ALL_PRIVILEGES:
                has = (
                    await s.execute(
                        text("SELECT has_table_privilege(:t, :p)"),
                        {"t": f'core."{table}"', "p": privilege},
                    )
                ).scalar_one()
                if has:
                    granted.add(privilege)
            assert granted == expected, table
        admin_flag = (
            await s.execute(
                text(
                    "SELECT has_column_privilege('core.\"user\"', 'is_platform_admin', 'INSERT') "
                    "OR has_column_privilege('core.\"user\"', 'is_platform_admin', 'UPDATE')"
                )
            )
        ).scalar_one()
        email_insert = (
            await s.execute(text("SELECT has_column_privilege('core.\"user\"', 'email', 'INSERT')"))
        ).scalar_one()
    assert admin_flag is False
    assert email_insert is True


async def test_public_has_no_access(app_db: Database) -> None:
    rows = await _rows(
        app_db,
        "SELECT 'function ' || p.proname AS obj FROM pg_catalog.pg_proc p, "
        "     LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
        "WHERE p.pronamespace = 'core'::regnamespace AND a.grantee = 0 "
        "UNION ALL "
        "SELECT 'schema core' FROM pg_catalog.pg_namespace n, "
        "     LATERAL aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) a "
        "WHERE n.nspname = 'core' AND a.grantee = 0 "
        "UNION ALL "
        "SELECT 'database ' || a.privilege_type FROM pg_catalog.pg_database d, "
        "     LATERAL aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a "
        "WHERE d.datname = current_database() AND a.grantee = 0",
    )
    assert [r.obj for r in rows] == []
