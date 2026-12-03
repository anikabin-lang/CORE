"""Job queue in PostgreSQL: the claim function, RLS, grants, state machine,
fencing and concurrency (Task 06, D-025).

Tenant work runs as ``core_app``. Cross-organisation claiming is exercised only
through ``core.claim_next_job``. ``core_job_claimer``'s own view is probed by
``core_migrator`` with ``SET ROLE`` (its only way in: INHERIT FALSE), which
also shows that FORCE ROW LEVEL SECURITY binds the function's owner.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import APP_ROLE, JOB_CLAIMER_ROLE, MIGRATOR_ROLE
from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from app.modules.jobs import service as jobs
from app.modules.jobs.errors import PermanentJobError, RetryableJobError
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Outcome
from tests.integration.jobkit import (
    ALL_KINDS,
    FAR_FUTURE,
    LEASE_S,
    add_media,
    claim,
    drain,
    enqueue,
    executions,
    expire_lease,
    job_row,
    make_due,
    marker,
    markers,
)
from tests.integration.rlskit import (
    CHECK_VIOLATION,
    FOREIGN_KEY_VIOLATION,
    INSUFFICIENT_PRIVILEGE,
    World,
    expect_error,
    plain_session,
    sqlstate,
)
from tests.testdb import TestDatabase

pytestmark = pytest.mark.integration

INVALID_PARAMETER = "22023"
WRONG_STATE = "55000"  # object_not_in_prerequisite_state


def ctx(org: uuid.UUID) -> TenantContext:
    return TenantContext(org)


@pytest.fixture
async def migrator(test_database: TestDatabase) -> AsyncIterator[asyncpg.Connection]:
    url = test_database.migrator_url
    conn = await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
        timeout=5,
    )
    yield conn
    await conn.close()


@pytest.fixture
async def wide_db(test_database: TestDatabase) -> AsyncIterator[Database]:
    """``core_app`` with enough connections for concurrent claimers."""
    db = Database(
        test_database.app_url, pool_size=12, max_overflow=0, application_name="core-tests"
    )
    yield db
    await db.dispose()


# ------------------------------------------------------------------ kinds


async def test_python_kinds_equal_the_database_kinds(drained: Database) -> None:
    async with plain_session(drained) as s:
        definition = (
            await s.execute(
                text(
                    "SELECT pg_catalog.pg_get_constraintdef(oid) FROM pg_catalog.pg_constraint "
                    "WHERE conrelid = 'core.job'::regclass AND conname = 'job_kind_check'"
                )
            )
        ).scalar_one()
    assert set(re.findall(r"'([a-z_]+)'::text", definition)) == {str(k) for k in JobKind}
    # The function accepts each kind (nothing is due) and refuses anything else.
    for kind in JobKind:
        assert await jobs.claim(drained, "w", [kind], LEASE_S) is None
    for kinds in (["no_such_kind"], [*ALL_KINDS, "no_such_kind"], []):
        await expect_error(
            drained,
            "SELECT * FROM core.claim_next_job('w', CAST(:k AS text[]), 30)",
            {"k": kinds},
            code=INVALID_PARAMETER,
        )


@pytest.mark.parametrize(
    ("worker", "lease"), [("", 30), ("x" * 201, 30), ("w", 29), ("w", 3601), (None, 30)]
)
async def test_claim_arguments_are_validated(
    app_db: Database, worker: str | None, lease: int
) -> None:
    await expect_error(
        app_db,
        "SELECT * FROM core.claim_next_job(:w, ARRAY['media_rendition'], :l)",
        {"w": worker, "l": lease},
        code=INVALID_PARAMETER,
    )


async def test_unknown_kind_is_rejected_by_the_table(app_db: Database, world: World) -> None:
    (media,) = await add_media(app_db, world.a)
    await expect_error(
        app_db,
        "INSERT INTO core.job (organization_id, kind, media_asset_id) "
        "VALUES (:org, 'inference', :m)",
        {"org": world.a.org, "m": media},
        code=CHECK_VIOLATION,
        ctx=ctx(world.a.org),
    )


# ------------------------------------------------------------- claiming


async def test_claims_due_jobs_of_every_organisation(drained: Database, world: World) -> None:
    db = drained
    job_a = await enqueue(db, world.a)
    job_b = await enqueue(db, world.b)
    await enqueue(db, world.a, available_at=FAR_FUTURE)  # not due

    first, second = await claim(db, "w1"), await claim(db, "w2")
    assert await claim(db, "w3") is None
    assert first is not None
    assert second is not None
    claimed = {(first.org_id, first.job_id), (second.org_id, second.job_id)}
    assert claimed == {(world.a.org, job_a), (world.b.org, job_b)}

    job = await job_row(db, first.org_id, first.job_id)
    assert (job.status, job.attempts, job.current_execution_id) == (
        "running",
        1,
        first.execution_id,
    )
    assert LEASE_S - 5 < job.lease_left_s <= LEASE_S
    (execution,) = await executions(db, first.org_id, first.job_id)
    assert (execution.id, execution.worker_id, execution.status, execution.attempt_no) == (
        first.execution_id,
        "w1",
        "running",
        1,
    )
    assert first.media_asset_id == job.media_asset_id


async def test_core_app_sees_only_its_own_organisations_jobs(
    drained: Database, world: World
) -> None:
    db = drained
    job_a = await enqueue(db, world.a)
    job_b = await enqueue(db, world.b, available_at=FAR_FUTURE)
    c = await claim(db)
    assert c is not None
    assert c.job_id == job_a

    async with plain_session(db) as s:  # no organisation: nothing at all
        for table in ("job", "job_execution"):
            assert (await s.execute(text(f"SELECT count(*) FROM core.{table}"))).scalar_one() == 0
    async with tenant_session(db, ctx(world.a.org)) as s:
        orgs = set((await s.execute(text("SELECT organization_id FROM core.job"))).scalars())
        assert orgs == {world.a.org}
        hidden = await s.execute(
            text("UPDATE core.job SET available_at = now() WHERE id = :id"), {"id": job_b}
        )
        assert hidden.rowcount == 0  # type: ignore[attr-defined]
        exec_orgs = set(
            (await s.execute(text("SELECT organization_id FROM core.job_execution"))).scalars()
        )
        assert exec_orgs == {world.a.org}
    # A job for another organisation cannot be inserted from A's context.
    (media_b,) = await add_media(db, world.b)
    await expect_error(
        db,
        "INSERT INTO core.job (organization_id, kind, media_asset_id) "
        "VALUES (:org, 'media_rendition', :m)",
        {"org": world.b.org, "m": media_b},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx(world.a.org),
    )
    # Nor can A's job point at B's media (composite tenant key).
    await expect_error(
        db,
        "INSERT INTO core.job (organization_id, kind, media_asset_id) "
        "VALUES (:org, 'media_rendition', :m)",
        {"org": world.a.org, "m": media_b},
        code=FOREIGN_KEY_VIOLATION,
        ctx=ctx(world.a.org),
    )


@pytest.mark.parametrize(
    "sql",
    [
        # Only the claim function starts an execution.
        "INSERT INTO core.job_execution (organization_id, job_id, attempt_no, worker_id, "
        "lease_seconds) VALUES (:org, :job, 1, 'me', 30)",
        # A new job is always queued with no attempts.
        "INSERT INTO core.job (organization_id, kind, media_asset_id, status) "
        "VALUES (:org, 'media_pending_expiry', :media, 'running')",
        "INSERT INTO core.job (organization_id, kind, media_asset_id, attempts) "
        "VALUES (:org, 'media_pending_expiry', :media, 1)",
        "UPDATE core.job SET attempts = 0 WHERE id = :job",
        "UPDATE core.job SET kind = 'media_pending_expiry' WHERE id = :job",
        "UPDATE core.job_execution SET worker_id = 'me' WHERE job_id = :job",
        "DELETE FROM core.job WHERE id = :job",
        "DELETE FROM core.job_execution WHERE job_id = :job",
        "TRUNCATE core.job_execution",
        "ALTER TABLE core.job NO FORCE ROW LEVEL SECURITY",
        "ALTER FUNCTION core.claim_next_job(text, text[], integer) SECURITY INVOKER",
        f"SET ROLE {JOB_CLAIMER_ROLE}",
    ],
)
async def test_core_app_cannot_bypass_the_queue(drained: Database, world: World, sql: str) -> None:
    job = await enqueue(drained, world.a)
    c = await claim(drained)
    assert c is not None
    assert c.job_id == job
    (media,) = await add_media(drained, world.a)
    await expect_error(
        drained,
        sql,
        {"org": world.a.org, "job": job, "media": media},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx(world.a.org),
    )


async def test_core_app_cannot_set_a_current_execution(drained: Database, world: World) -> None:
    """Even with the execution id in hand, only the claimer may (re)start one."""
    job = await enqueue(drained, world.a, max_attempts=3)
    c = await claim(drained)
    assert c is not None
    await jobs.fail(drained, c, RetryableJobError("boom"), backoff_base_s=60, backoff_max_s=60)
    await expect_error(
        drained,
        "UPDATE core.job SET status = 'running', current_execution_id = :e, "
        "lease_expires_at = now() + interval '1 hour' WHERE id = :job",
        {"e": c.execution_id, "job": job},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=ctx(world.a.org),
    )


# --------------------------------------------------- the claimer's privileges


async def test_claimer_is_limited_to_the_queue(app_db: Database) -> None:
    async with plain_session(app_db) as s:
        role = (
            await s.execute(
                text(
                    "SELECT rolcanlogin, rolinherit, rolbypassrls, rolsuper "
                    "FROM pg_catalog.pg_roles WHERE rolname = :r"
                ),
                {"r": JOB_CLAIMER_ROLE},
            )
        ).one()
        assert tuple(role) == (False, False, False, False)
        privileges = (
            await s.execute(
                text(
                    "SELECT c.relname, p.privilege FROM pg_catalog.pg_class c, "
                    "unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES',"
                    "'TRIGGER']) AS p(privilege) "
                    "WHERE c.relnamespace = 'core'::regnamespace AND c.relkind IN ('r', 'v', 'm') "
                    "AND (pg_catalog.has_table_privilege(:r, c.oid, p.privilege) OR CASE "
                    "WHEN p.privilege IN ('SELECT', 'INSERT', 'UPDATE', 'REFERENCES') "
                    "THEN pg_catalog.has_any_column_privilege(:r, c.oid, p.privilege) END) "
                    "ORDER BY 1, 2"
                ),
                {"r": JOB_CLAIMER_ROLE},
            )
        ).all()
        # Column-level only, and only on the two queue tables.
        assert [tuple(r) for r in privileges] == [
            ("job", "SELECT"),
            ("job", "UPDATE"),
            ("job_execution", "INSERT"),
            ("job_execution", "SELECT"),
            ("job_execution", "UPDATE"),
        ]
        table_level = (
            await s.execute(
                text(
                    "SELECT count(*) FROM information_schema.role_table_grants WHERE grantee = :r"
                ),
                {"r": JOB_CLAIMER_ROLE},
            )
        ).scalar_one()
        assert table_level == 0
        # It cannot read error details, nor create anything.
        assert (
            await s.execute(
                text(
                    "SELECT has_column_privilege(:r, 'core.job', 'last_error_detail', 'SELECT') "
                    "OR has_schema_privilege(:r, 'core', 'CREATE') "
                    "OR has_database_privilege(:r, current_database(), 'CREATE')"
                ),
                {"r": JOB_CLAIMER_ROLE},
            )
        ).scalar_one() is False
        owned = (
            await s.execute(
                text(
                    "SELECT 'function ' || proname FROM pg_catalog.pg_proc "
                    "WHERE proowner = to_regrole(:r) "
                    "UNION ALL SELECT 'relation ' || relname FROM pg_catalog.pg_class "
                    "WHERE relowner = to_regrole(:r) "
                    "UNION ALL SELECT 'schema ' || nspname FROM pg_catalog.pg_namespace "
                    "WHERE nspowner = to_regrole(:r)"
                ),
                {"r": JOB_CLAIMER_ROLE},
            )
        ).scalars()
        assert list(owned) == ["function claim_next_job"]
        function = (
            await s.execute(
                text(
                    "SELECT prosecdef, proconfig, "
                    "has_function_privilege(:app, p.oid, 'EXECUTE') AS app, "
                    "has_function_privilege(:migrator, p.oid, 'EXECUTE') AS migrator, "
                    "has_function_privilege('public', p.oid, 'EXECUTE') AS public "
                    "FROM pg_catalog.pg_proc p WHERE p.oid = "
                    "'core.claim_next_job(text, text[], integer)'::regprocedure"
                ),
                {"app": APP_ROLE, "migrator": MIGRATOR_ROLE},
            )
        ).one()
        assert function.prosecdef is True
        assert function.proconfig == ["search_path=pg_catalog, pg_temp"]
        assert (function.app, function.migrator, function.public) == (True, False, False)
        forced = (
            await s.execute(
                text(
                    "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_catalog.pg_class "
                    "WHERE oid IN ('core.job'::regclass, 'core.job_execution'::regclass) "
                    "ORDER BY 1"
                )
            )
        ).all()
        assert [tuple(r) for r in forced] == [("job", True, True), ("job_execution", True, True)]


async def _as_claimer(conn: asyncpg.Connection, sql: str) -> Any:
    """Run ``sql`` as core_job_claimer (via SET ROLE) in a transaction."""
    async with conn.transaction():
        await conn.execute(f"SET LOCAL ROLE {JOB_CLAIMER_ROLE}")
        if ";" in sql:  # several statements: no result rows needed
            return await conn.execute(sql)
        return await conn.fetch(sql)


async def test_claimer_sees_only_unfinished_queue_rows(
    drained: Database, world: World, migrator: asyncpg.Connection
) -> None:
    queued = await enqueue(drained, world.b, available_at=FAR_FUTURE)
    done = await enqueue(drained, world.a)
    c = await claim(drained)
    assert c is not None
    assert c.job_id == done
    assert await jobs.finish(drained, c) is Outcome.SUCCEEDED

    rows = await _as_claimer(migrator, "SELECT id, status FROM core.job")
    statuses = {r["status"] for r in rows}
    assert statuses <= {"queued", "running"}
    ids = {r["id"] for r in rows}
    assert queued in ids
    assert done not in ids
    finished_executions = await _as_claimer(
        migrator, "SELECT count(*) FROM core.job_execution WHERE status <> 'running'"
    )
    assert finished_executions[0][0] == 0


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT count(*) FROM core.site",
        "SELECT count(*) FROM core.media_asset",
        'SELECT count(*) FROM core."user"',
        "SELECT last_error_detail FROM core.job",
        "SELECT worker_id FROM core.job_execution",
        "INSERT INTO core.job (organization_id, kind) SELECT id, 'media_rendition' "
        "FROM core.organization LIMIT 1",
        "UPDATE core.job SET status = 'cancelled'",  # not a move the claimer makes
        "UPDATE core.job SET available_at = now()",
        "DELETE FROM core.job",
        "UPDATE core.job_execution SET status = 'succeeded'",
        "SET LOCAL row_security = off; SELECT count(*) FROM core.job",
        "CREATE TABLE core.intruder (id int)",
        "ALTER TABLE core.job NO FORCE ROW LEVEL SECURITY",
    ],
)
async def test_claimer_cannot_reach_anything_else(
    drained: Database, world: World, migrator: asyncpg.Connection, sql: str
) -> None:
    await enqueue(drained, world.a, available_at=FAR_FUTURE)
    # A running execution must exist: the guard on job_execution refuses the
    # claimer's UPDATE per row, so it is only reached when there is a row.
    await enqueue(drained, world.a)
    assert await claim(drained) is not None
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await _as_claimer(migrator, sql)


async def test_force_rls_binds_the_security_definer(
    drained: Database, world: World, migrator: asyncpg.Connection
) -> None:
    """Without its policy the function's owner sees no job: SECURITY DEFINER
    alone grants no cross-tenant visibility. (DDL rolled back.)"""
    await enqueue(drained, world.a)
    claim_sql = "SELECT * FROM core.claim_next_job('probe', ARRAY['media_rendition'], 30)"

    async def probe(drop_policy: bool) -> int:
        tx = migrator.transaction()
        await tx.start()
        try:
            if drop_policy:
                await migrator.execute("DROP POLICY claimer_select ON core.job")
            await migrator.execute(f"SET LOCAL ROLE {JOB_CLAIMER_ROLE}")
            return len(await migrator.fetch(claim_sql))
        finally:
            await tx.rollback()

    assert await probe(drop_policy=False) == 1
    assert await probe(drop_policy=True) == 0
    assert await claim(drained) is not None  # still queued: both probes rolled back


# ----------------------------------------------------------- concurrency


async def test_concurrent_claimers_get_one_job_once(wide_db: Database, world: World) -> None:
    for _ in range(5):
        await drain(wide_db)
        job = await enqueue(wide_db, world.a)
        results = await asyncio.gather(*(claim(wide_db, f"w{i}") for i in range(10)))
        winners = [r for r in results if r is not None]
        assert len(winners) == 1
        assert winners[0].job_id == job
        assert len(await executions(wide_db, world.a.org, job)) == 1
        # Don't leave it running: its 30 s lease would lapse in the middle of a later test.
        await expire_lease(wide_db, world.a.org, job)
    await drain(wide_db)


async def test_many_jobs_many_claimers_each_claimed_exactly_once(
    wide_db: Database, world: World
) -> None:
    await drain(wide_db)
    media_a = await add_media(wide_db, world.a, 15)
    media_b = await add_media(wide_db, world.b, 15)
    expected = {await enqueue(wide_db, world.a, m) for m in media_a} | {
        await enqueue(wide_db, world.b, m) for m in media_b
    }

    async def worker(name: str) -> list[uuid.UUID]:
        got = []
        while (c := await claim(wide_db, name)) is not None:
            got.append(c.job_id)
        return got

    batches = await asyncio.gather(*(worker(f"w{i}") for i in range(10)))
    claimed = [job for batch in batches for job in batch]
    assert len(claimed) == len(set(claimed)) == len(expected)
    assert set(claimed) == expected
    assert sum(1 for b in batches if b) > 1  # the work really was spread
    # Don't leave them running: their 30 s leases would lapse in the middle of later tests.
    for job_id in expected:
        for org in (world.a.org, world.b.org):
            await expire_lease(wide_db, org, job_id)
    await drain(wide_db)


async def test_claim_skips_a_job_being_finalised(drained: Database, world: World) -> None:
    """A row locked by a finishing transaction is skipped, not waited for."""
    job = await enqueue(drained, world.a)
    c = await claim(drained)
    assert c is not None
    assert c.job_id == job
    await expire_lease(drained, world.a.org, job)
    async with tenant_session(drained, ctx(world.a.org)) as s:
        await s.execute(text("SELECT 1 FROM core.job WHERE id = :id FOR UPDATE"), {"id": job})
        # Expired and claimable, but locked: the claim returns at once with nothing.
        assert await asyncio.wait_for(claim(drained, "other"), timeout=5) is None
    taken = await claim(drained, "other")
    assert taken is not None
    assert taken.job_id == job


# ------------------------------------------------------- leases and fencing


async def test_stale_worker_cannot_finish_after_takeover(drained: Database, world: World) -> None:
    db, org = drained, world.a.org
    job = await enqueue(db, world.a)
    a = await claim(db, "worker-a")
    assert a is not None
    await expire_lease(db, org, job)

    b = await claim(db, "worker-b")
    assert b is not None
    assert b.job_id == job
    assert b.execution_id != a.execution_id
    assert b.attempt_no == 2
    lost, current = await executions(db, org, job)
    assert (lost.id, lost.status, lost.error_code) == (a.execution_id, "lost", "lease_expired")
    assert lost.finished_at is not None
    assert (current.id, current.status) == (b.execution_id, "running")

    # A comes back: every fenced call is refused and writes nothing.
    assert await jobs.heartbeat(db, a, LEASE_S) is None
    assert await jobs.finish(db, a, marker("A")) is Outcome.NOT_CURRENT
    assert (
        await jobs.fail(db, a, PermanentJobError("x"), backoff_base_s=1, backoff_max_s=1)
        is Outcome.NOT_CURRENT
    )
    assert await markers(db, org) == []
    row = await job_row(db, org, job)
    assert (row.status, row.current_execution_id) == ("running", b.execution_id)

    assert await jobs.finish(db, b, marker("B")) is Outcome.SUCCEEDED
    assert await jobs.finish(db, a, marker("A late")) is Outcome.NOT_CURRENT
    assert await markers(db, org) == ["B"]
    row = await job_row(db, org, job)
    assert (row.status, row.attempts, row.current_execution_id) == ("succeeded", 2, None)
    assert [e.status for e in await executions(db, org, job)] == ["lost", "succeeded"]


async def test_heartbeat_extends_the_lease(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a)
    c = await claim(drained, lease_s=30)
    assert c is not None
    before = await executions(drained, world.a.org, job)
    renewed = await jobs.heartbeat(drained, c, 600)
    assert renewed is not None
    assert renewed > c.lease_expires_at
    row = await job_row(drained, world.a.org, job)
    assert 590 < row.lease_left_s <= 600
    (after,) = await executions(drained, world.a.org, job)
    assert after.heartbeat_at > before[0].heartbeat_at


async def test_duplicate_finalisation_is_harmless(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a)
    c = await claim(drained)
    assert c is not None
    assert await jobs.finish(drained, c, marker("once")) is Outcome.SUCCEEDED
    assert await jobs.finish(drained, c, marker("twice")) is Outcome.NOT_CURRENT
    assert (
        await jobs.fail(drained, c, RetryableJobError("x"), backoff_base_s=1, backoff_max_s=1)
        is Outcome.NOT_CURRENT
    )
    assert await markers(drained, world.a.org) == ["once"]
    assert (await job_row(drained, world.a.org, job)).status == "succeeded"


# ----------------------------------------------------- retries and failure


async def test_retry_backoff_then_attempts_exhausted(drained: Database, world: World) -> None:
    db, org = drained, world.a.org
    job = await enqueue(db, world.a, max_attempts=2)
    first = await claim(db)
    assert first is not None
    outcome = await jobs.fail(
        db,
        first,
        RetryableJobError("storage_unavailable", "S3 503"),
        backoff_base_s=100,
        backoff_max_s=1000,
    )
    assert outcome is Outcome.RESCHEDULED
    row = await job_row(db, org, job)
    assert (row.status, row.attempts, row.current_execution_id, row.finished_at) == (
        "queued",
        1,
        None,
        None,
    )
    assert 95 < row.due_in_s <= 100
    assert (row.last_error_code, row.last_error_detail) == ("storage_unavailable", "S3 503")
    assert await claim(db) is None  # backing off

    await make_due(db, org, job)
    second = await claim(db)
    assert second is not None
    assert second.attempt_no == 2
    outcome = await jobs.fail(
        db, second, RetryableJobError("storage_unavailable"), backoff_base_s=100, backoff_max_s=1000
    )
    assert outcome is Outcome.FAILED
    row = await job_row(db, org, job)
    assert (row.status, row.attempts, row.last_error_code) == ("failed", 2, "attempts_exhausted")
    assert row.finished_at is not None
    assert [(e.status, e.error_code) for e in await executions(db, org, job)] == [
        ("failed", "storage_unavailable"),
        ("failed", "storage_unavailable"),
    ]


async def test_permanent_failure_does_not_retry(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a, max_attempts=5)
    c = await claim(drained)
    assert c is not None
    outcome = await jobs.fail(
        drained, c, PermanentJobError("unsupported_image"), backoff_base_s=1, backoff_max_s=1
    )
    assert outcome is Outcome.FAILED
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.attempts, row.last_error_code) == ("failed", 1, "unsupported_image")


async def test_expired_lease_on_the_last_attempt_fails_the_job(
    drained: Database, world: World
) -> None:
    job = await enqueue(drained, world.a, max_attempts=1)
    c = await claim(drained)
    assert c is not None
    await expire_lease(drained, world.a.org, job)
    assert await claim(drained, "other") is None
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.last_error_code, row.current_execution_id) == (
        "failed",
        "attempts_exhausted",
        None,
    )
    assert [e.status for e in await executions(drained, world.a.org, job)] == ["lost"]


async def test_cancellation(drained: Database, world: World) -> None:
    db, org = drained, world.a.org
    queued = await enqueue(db, world.a, available_at=FAR_FUTURE)
    running = await enqueue(db, world.a)
    c = await claim(db)
    assert c is not None
    assert c.job_id == running

    async with tenant_session(db, ctx(world.b.org)) as s:  # another organisation
        assert await jobs.cancel(s, world.b.org, queued) is None
    async with tenant_session(db, ctx(org)) as s:
        assert await jobs.cancel(s, org, queued) == "cancelled"
        assert await jobs.cancel(s, org, running) == "cancelled"
    async with tenant_session(db, ctx(org)) as s:
        assert await jobs.cancel(s, org, running) == "cancelled"  # no-op

    # The cancelled worker is fenced out.
    assert await jobs.heartbeat(db, c, LEASE_S) is None
    assert await jobs.finish(db, c, marker("cancelled")) is Outcome.NOT_CURRENT
    assert await markers(db, org) == []
    assert [e.status for e in await executions(db, org, running)] == ["cancelled"]
    for job in (queued, running):
        row = await job_row(db, org, job)
        assert (row.status, row.current_execution_id) == ("cancelled", None)
        assert row.finished_at is not None


# --------------------------------------------------------- state machine


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE core.job SET status = 'queued', finished_at = NULL WHERE id = :job",
        "UPDATE core.job SET status = 'cancelled' WHERE id = :job",
        "UPDATE core.job SET available_at = now() WHERE id = :job",
        "UPDATE core.job_execution SET status = 'failed' WHERE job_id = :job",
        "UPDATE core.job_execution SET heartbeat_at = now() WHERE job_id = :job",
    ],
)
async def test_finished_jobs_and_executions_never_change(
    drained: Database, world: World, sql: str
) -> None:
    job = await enqueue(drained, world.a)
    c = await claim(drained)
    assert c is not None
    assert await jobs.finish(drained, c) is Outcome.SUCCEEDED
    await expect_error(drained, sql, {"job": job}, code=WRONG_STATE, ctx=ctx(world.a.org))


async def test_queued_job_cannot_skip_to_succeeded(app_db: Database, world: World) -> None:
    job = await enqueue(app_db, world.a, available_at=FAR_FUTURE)
    await expect_error(
        app_db,
        "UPDATE core.job SET status = 'succeeded', finished_at = now() WHERE id = :job",
        {"job": job},
        code=WRONG_STATE,
        ctx=ctx(world.a.org),
    )


async def test_running_requires_a_lease(app_db: Database, world: World) -> None:
    job = await enqueue(app_db, world.a, available_at=FAR_FUTURE)
    await expect_error(
        app_db,
        "UPDATE core.job SET status = 'running' WHERE id = :job",
        {"job": job},
        code=CHECK_VIOLATION,
        ctx=ctx(world.a.org),
    )


# --------------------------------------------------------------- enqueue


async def test_enqueue_is_part_of_the_callers_transaction(app_db: Database, world: World) -> None:
    (media,) = await add_media(app_db, world.a)

    class DomainFailure(Exception):
        pass

    async def enqueue_then(failure: str) -> None:
        async with tenant_session(app_db, ctx(world.a.org)) as s:
            await jobs.enqueue(
                s, world.a.org, JobKind.MEDIA_RENDITION, media_asset_id=media, max_attempts=3
            )
            if failure == "python":
                raise DomainFailure
            await s.execute(text("SELECT 1/0"))

    with pytest.raises(DomainFailure):
        await enqueue_then("python")
    async with tenant_session(app_db, ctx(world.a.org)) as s:
        count = (
            await s.execute(
                text("SELECT count(*) FROM core.job WHERE media_asset_id = :m"), {"m": media}
            )
        ).scalar_one()
    assert count == 0

    # A failing statement later in the caller's transaction also takes the job with it.
    with pytest.raises(DBAPIError) as info:
        await enqueue_then("database")
    assert sqlstate(info.value) == "22012"
    async with tenant_session(app_db, ctx(world.a.org)) as s:
        count = (
            await s.execute(
                text("SELECT count(*) FROM core.job WHERE media_asset_id = :m"), {"m": media}
            )
        ).scalar_one()
    assert count == 0


async def test_enqueue_is_idempotent_per_kind_and_target(app_db: Database, world: World) -> None:
    (media,) = await add_media(app_db, world.a)
    first = await enqueue(app_db, world.a, media, available_at=FAR_FUTURE)
    again = await enqueue(app_db, world.a, media, available_at=FAR_FUTURE)
    other = await enqueue(
        app_db, world.a, media, kind=JobKind.MEDIA_PENDING_EXPIRY, available_at=FAR_FUTURE
    )
    assert first == again != other
