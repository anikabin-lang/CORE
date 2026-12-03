"""The worker loop against PostgreSQL, as ``core_app`` (Task 06, D-025).

Handlers here are test doubles registered for ``media_rendition``; no real
rendition exists yet.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
import structlog
from sqlalchemy import text

from app.core.config import APP_ROLE
from app.core.db import Database
from app.modules.jobs.errors import PermanentJobError
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Apply, Claim, Outcome
from app.worker.loop import Worker, WorkerConfig
from tests.integration.jobkit import (
    claim,
    enqueue,
    executions,
    expire_lease,
    job_row,
    marker,
    markers,
)
from tests.integration.rlskit import World
from tests.testdb import TestDatabase

pytestmark = pytest.mark.integration

SECRET = "postgresql://core_app:s3cr3t-value@db/core"


def config(**overrides: Any) -> WorkerConfig:
    values: dict[str, Any] = {
        "worker_id": "test-worker",
        "poll_interval_s": 0.05,
        "shutdown_grace_s": 0.1,
        "lease_s": 30,
        "heartbeat_interval_s": 0.05,
        "backoff_base_s": 60,
        "backoff_max_s": 600,
    }
    return WorkerConfig(**(values | overrides))


class Handler:
    """Runs ``body`` for each claim; records what it saw."""

    def __init__(self, body: Any) -> None:
        self.body = body
        self.claims: list[Claim] = []
        self.cancelled = False

    async def run(self, claim: Claim) -> Apply | None:
        self.claims.append(claim)
        try:
            result: Apply | None = await self.body(claim)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return result


def worker(db: Database, handler: Handler, **overrides: Any) -> Worker:
    return Worker(db, config(**overrides), {JobKind.MEDIA_RENDITION: handler})


async def test_success_applies_domain_writes_in_the_finishing_transaction(
    drained: Database, world: World
) -> None:
    job = await enqueue(drained, world.a)

    async def body(c: Claim) -> Apply:
        return marker(f"rendered {c.media_asset_id}")

    handler = Handler(body)
    assert await worker(drained, handler).run_once() is Outcome.SUCCEEDED
    assert [c.job_id for c in handler.claims] == [job]
    assert handler.claims[0].org_id == world.a.org
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.attempts) == ("succeeded", 1)
    assert await markers(drained, world.a.org) == [f"rendered {row.media_asset_id}"]
    assert await worker(drained, handler).run_once() is None  # nothing left


async def test_unexpected_errors_are_retried_without_storing_their_message(
    drained: Database, world: World
) -> None:
    job = await enqueue(drained, world.a)

    async def body(c: Claim) -> Apply:
        raise RuntimeError(f"could not connect to {SECRET}")

    with structlog.testing.capture_logs() as logs:
        outcome = await worker(drained, Handler(body)).run_once()
    assert outcome is Outcome.RESCHEDULED
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.last_error_code, row.last_error_detail) == (
        "queued",
        "unexpected_error",
        "RuntimeError",
    )
    assert 55 < row.due_in_s <= 60  # first backoff = base
    (execution,) = await executions(drained, world.a.org, job)
    assert (execution.error_code, execution.error_detail) == ("unexpected_error", "RuntimeError")
    assert "s3cr3t" not in repr(logs)
    assert any(e["event"] == "job.finished" and e["outcome"] == "rescheduled" for e in logs)


@pytest.mark.parametrize("statement", ["SELECT 1 / 0", "SELECT * FROM core.no_such_table"])
async def test_a_failing_apply_is_retried_and_the_worker_keeps_going(
    drained: Database, world: World, statement: str
) -> None:
    """An error in the domain writes (not a JobError, not a lost connection)
    rolls them back and reschedules the job; it never stops the worker."""
    job = await enqueue(drained, world.a)

    async def body(c: Claim) -> Apply:
        async def apply(s: Any) -> None:
            await marker("never written")(s)
            await s.execute(text(statement))

        return apply

    w = worker(drained, Handler(body))
    assert await w.run_once() is Outcome.RESCHEDULED
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.last_error_code) == ("queued", "unexpected_error")
    assert row.last_error_detail in {"DBAPIError", "ProgrammingError", "DataError"}
    assert await markers(drained, world.a.org) == []

    # And the loop itself survives an exception escaping an iteration.
    halt = asyncio.Event()

    async def explode(stop: asyncio.Event | None = None) -> Outcome | None:
        halt.set()
        raise ValueError("boom")

    w.run_once = explode  # type: ignore[method-assign]
    with structlog.testing.capture_logs() as logs:
        await asyncio.wait_for(w.run(halt), 5)
    assert any(e["event"] == "worker.iteration_failed" for e in logs)
    assert "boom" not in repr(logs)


async def test_permanent_errors_fail_the_job(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a, max_attempts=5)

    async def body(c: Claim) -> Apply:
        raise PermanentJobError("unsupported_image", "not a JPEG")

    assert await worker(drained, Handler(body)).run_once() is Outcome.FAILED
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.attempts, row.last_error_code) == ("failed", 1, "unsupported_image")


async def test_a_worker_that_loses_its_lease_stops_and_writes_nothing(
    drained: Database, world: World
) -> None:
    """A claims; its lease expires; B reclaims; A's heartbeat sees it is no
    longer current, cancels its handler and writes nothing."""
    job = await enqueue(drained, world.a)
    started, release = asyncio.Event(), asyncio.Event()

    async def body(c: Claim) -> Apply:
        started.set()
        await release.wait()
        return marker("A")

    handler = Handler(body)
    a = asyncio.create_task(worker(drained, handler, worker_id="worker-a").run_once())
    await asyncio.wait_for(started.wait(), 5)
    await expire_lease(drained, world.a.org, job)
    b = await claim(drained, "worker-b")
    assert b is not None
    assert b.job_id == job

    assert await asyncio.wait_for(a, 5) is Outcome.NOT_CURRENT
    assert handler.cancelled
    assert await markers(drained, world.a.org) == []
    lost, running = await executions(drained, world.a.org, job)
    assert (lost.worker_id, lost.status) == ("worker-a", "lost")
    assert (running.worker_id, running.status) == ("worker-b", "running")


async def test_heartbeats_keep_a_long_job_alive(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a)
    beats = 0

    async def body(c: Claim) -> Apply:
        nonlocal beats
        previous = None
        for _ in range(4):
            await asyncio.sleep(0.08)
            (execution,) = await executions(drained, c.org_id, c.job_id)
            if previous is not None and execution.heartbeat_at > previous:
                beats += 1
            previous = execution.heartbeat_at
        return marker("long")

    assert await worker(drained, Handler(body)).run_once() is Outcome.SUCCEEDED
    assert beats >= 2
    assert (await job_row(drained, world.a.org, job)).status == "succeeded"


async def test_no_transaction_is_open_while_a_handler_runs(
    drained: Database, world: World, test_database: TestDatabase
) -> None:
    await enqueue(drained, world.a)
    probe = Database(test_database.app_url, pool_size=1, max_overflow=0, application_name="probe")
    seen: list[int] = []

    async def body(c: Claim) -> Apply | None:
        await asyncio.sleep(0.12)  # let a heartbeat or two happen
        async with probe.engine.connect() as conn:
            open_tx = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM pg_catalog.pg_stat_activity "
                        "WHERE usename = :role AND application_name = 'core-tests' "
                        "AND xact_start IS NOT NULL AND pid <> pg_backend_pid()"
                    ),
                    {"role": APP_ROLE},
                )
            ).scalar_one()
        seen.append(open_tx)
        return None

    try:
        assert await worker(drained, Handler(body)).run_once() is Outcome.SUCCEEDED
    finally:
        await probe.dispose()
    assert seen == [0]


async def test_shutdown_gives_up_the_running_job_for_a_retry(
    drained: Database, world: World
) -> None:
    job = await enqueue(drained, world.a)
    started = asyncio.Event()

    async def body(c: Claim) -> Apply:
        started.set()
        await asyncio.sleep(3600)
        return marker("never")

    handler, stop = Handler(body), asyncio.Event()
    run = asyncio.create_task(worker(drained, handler, shutdown_grace_s=0.05).run(stop))
    await asyncio.wait_for(started.wait(), 5)
    stop.set()
    await asyncio.wait_for(run, 5)
    assert handler.cancelled
    row = await job_row(drained, world.a.org, job)
    assert (row.status, row.last_error_code) == ("queued", "worker_shutdown")
    assert await markers(drained, world.a.org) == []


async def test_shutdown_lets_a_quick_job_finish(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a)
    started = asyncio.Event()

    async def body(c: Claim) -> Apply:
        started.set()
        await asyncio.sleep(0.1)
        return marker("finished during grace")

    handler, stop = Handler(body), asyncio.Event()
    run = asyncio.create_task(worker(drained, handler, shutdown_grace_s=5).run(stop))
    await asyncio.wait_for(started.wait(), 5)
    stop.set()
    await asyncio.wait_for(run, 5)
    assert not handler.cancelled
    assert (await job_row(drained, world.a.org, job)).status == "succeeded"


async def test_a_worker_without_handlers_claims_nothing(drained: Database, world: World) -> None:
    job = await enqueue(drained, world.a)
    stop = asyncio.Event()
    run = asyncio.create_task(Worker(drained, config(), {}).run(stop))
    await asyncio.sleep(0.1)
    stop.set()
    await asyncio.wait_for(run, 5)
    assert (await job_row(drained, world.a.org, job)).status == "queued"


async def test_the_worker_only_claims_kinds_it_handles(drained: Database, world: World) -> None:
    other = await enqueue(drained, world.a, kind=JobKind.MEDIA_PENDING_EXPIRY)

    async def body(c: Claim) -> Apply | None:
        return None

    assert await worker(drained, Handler(body)).run_once() is None
    assert (await job_row(drained, world.a.org, other)).status == "queued"


async def test_role_check_refuses_the_migrator(test_database: TestDatabase) -> None:
    app = Database(test_database.app_url, pool_size=1, max_overflow=0)
    migrator = Database(test_database.migrator_url, pool_size=1, max_overflow=0)
    try:
        assert await app.role_problems() == []
        assert set(await migrator.role_problems()) == {
            "bypassrls",
            "owns_core_objects",
            "has_role_memberships",
        }
    finally:
        await app.dispose()
        await migrator.dispose()
