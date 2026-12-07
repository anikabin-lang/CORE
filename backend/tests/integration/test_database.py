from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session

pytestmark = pytest.mark.integration

ORG_A = uuid.UUID("00000000-0000-7000-8000-00000000000a")
ORG_B = uuid.UUID("00000000-0000-7000-8000-00000000000b")
USER_1 = uuid.UUID("00000000-0000-7000-8000-000000000001")

# The RLS policies (Task 03) compare against exactly this expression.
CURRENT_ORG = text("SELECT NULLIF(current_setting('app.org_id', true), '')")
CURRENT_USER_ID = text("SELECT NULLIF(current_setting('app.user_id', true), '')")
BACKEND_PID = text("SELECT pg_backend_pid()")


async def _outside_tenant(db: Database) -> tuple[int, str | None]:
    """Run a plain transaction on the pool and report pid and visible org setting."""
    async with db.sessionmaker() as session, session.begin():
        pid = (await session.execute(BACKEND_PID)).scalar_one()
        org = (await session.execute(CURRENT_ORG)).scalar_one()
    return pid, org


async def test_server_is_a_supported_postgresql(single_connection_db: Database) -> None:
    async with single_connection_db.engine.connect() as conn:
        version_num = (await conn.execute(text("SHOW server_version_num"))).scalar_one()
    # 18 is the reference; 17 is supported for managed hosts without it (D-052).
    assert int(version_num) // 10000 in (17, 18)


async def test_tenant_context_visible_inside_transaction(single_connection_db: Database) -> None:
    async with tenant_session(single_connection_db, TenantContext(ORG_A, USER_1)) as s:
        assert (await s.execute(CURRENT_ORG)).scalar_one() == str(ORG_A)
        assert (await s.execute(CURRENT_USER_ID)).scalar_one() == str(USER_1)
        # Still set on a later statement in the same transaction.
        await s.execute(text("SELECT 1"))
        assert (await s.execute(CURRENT_ORG)).scalar_one() == str(ORG_A)


async def test_tenant_context_does_not_leak_after_commit(single_connection_db: Database) -> None:
    async with tenant_session(single_connection_db, TenantContext(ORG_A)) as s:
        pid_inside = (await s.execute(BACKEND_PID)).scalar_one()

    pid_after, org_after = await _outside_tenant(single_connection_db)
    assert pid_after == pid_inside, "test must reuse the same pooled connection"
    assert org_after is None


async def test_tenant_context_does_not_leak_after_rollback(single_connection_db: Database) -> None:
    class Boom(Exception):
        pass

    seen: dict[str, int] = {}

    async def fail_inside_tenant_session() -> None:
        async with tenant_session(single_connection_db, TenantContext(ORG_A)) as s:
            seen["pid"] = (await s.execute(BACKEND_PID)).scalar_one()
            raise Boom

    with pytest.raises(Boom):
        await fail_inside_tenant_session()
    pid_inside = seen["pid"]

    pid_after, org_after = await _outside_tenant(single_connection_db)
    assert pid_after == pid_inside
    assert org_after is None


async def test_consecutive_tenants_on_one_connection_are_isolated(
    single_connection_db: Database,
) -> None:
    async with tenant_session(single_connection_db, TenantContext(ORG_A, USER_1)) as s:
        pid_a = (await s.execute(BACKEND_PID)).scalar_one()
        assert (await s.execute(CURRENT_ORG)).scalar_one() == str(ORG_A)

    async with tenant_session(single_connection_db, TenantContext(ORG_B)) as s:
        pid_b = (await s.execute(BACKEND_PID)).scalar_one()
        assert (await s.execute(CURRENT_ORG)).scalar_one() == str(ORG_B)
        # user_id from the previous tenant must not survive either
        assert (await s.execute(CURRENT_USER_ID)).scalar_one() is None

    assert pid_a == pid_b


async def test_control_session_level_setting_does_leak(single_connection_db: Database) -> None:
    """Control case: proves the leak tests above can detect a leak.

    ``set_config(..., false)`` is session-level and survives the transaction on
    the same pooled connection. ``tenant_session`` must never do this.
    """
    async with single_connection_db.sessionmaker() as session, session.begin():
        pid_inside = (await session.execute(BACKEND_PID)).scalar_one()
        await session.execute(text("SELECT set_config('app.org_id', :v, false)"), {"v": str(ORG_B)})
    try:
        pid_after, org_after = await _outside_tenant(single_connection_db)
        assert pid_after == pid_inside
        assert org_after == str(ORG_B)
    finally:
        # Clean up so the pooled connection is not left with a session setting.
        async with single_connection_db.sessionmaker() as session, session.begin():
            await session.execute(text("RESET app.org_id"))
