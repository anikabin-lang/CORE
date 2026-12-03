"""Claim, run, heartbeat and finalise jobs (BACKEND_GUIDELINES.md §5, D-025).

Per job:

1. ``claim`` (one short transaction, through ``core.claim_next_job``).
2. Run the handler with no transaction open, while a heartbeat task renews the
   lease every ``job_heartbeat_interval_s`` (one short tenant transaction each).
3. Finalise in one short, fenced tenant transaction: ``finish`` (with the
   handler's domain writes) or ``fail`` (retry with backoff, or fail).

If a heartbeat finds the execution is no longer current (lease taken over, or
job cancelled), or no heartbeat has succeeded before the lease would have
expired, the handler is cancelled and nothing is written. On shutdown the
worker stops claiming, gives the running job ``worker_shutdown_grace_s`` to
finish, then cancels it and records a retryable ``worker_shutdown`` failure.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
import time
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import Database
from app.core.logging import get_logger
from app.modules.jobs import service as jobs
from app.modules.jobs.errors import JobError, RetryableJobError
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Claim, Outcome
from app.worker.handlers import FailureAware, JobHandler

log = get_logger("app.worker")

# Database trouble the worker survives by waiting (never logged with messages,
# which can contain connection details).
TRANSIENT = (DBAPIError, InterfaceError, OperationalError, OSError, TimeoutError)


def _connection_trouble(exc: BaseException) -> bool:
    """True for a lost or failing connection; False for an error in the SQL
    itself (constraint, syntax), which retrying the same finish cannot fix."""
    if isinstance(exc, (InterfaceError, OperationalError, OSError, TimeoutError)):
        return True
    return isinstance(exc, DBAPIError) and exc.connection_invalidated


def default_worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"[:200]


@dataclass(frozen=True)
class WorkerConfig:
    worker_id: str
    poll_interval_s: float
    shutdown_grace_s: float
    lease_s: int
    heartbeat_interval_s: float
    backoff_base_s: float
    backoff_max_s: float

    @classmethod
    def from_settings(cls, settings: Settings) -> WorkerConfig:
        return cls(
            worker_id=settings.worker_id or default_worker_id(),
            poll_interval_s=settings.worker_poll_interval_s,
            shutdown_grace_s=settings.worker_shutdown_grace_s,
            lease_s=settings.job_lease_s,
            heartbeat_interval_s=settings.job_heartbeat_interval_s,
            backoff_base_s=settings.job_backoff_base_s,
            backoff_max_s=settings.job_backoff_max_s,
        )


def _fields(c: Claim) -> dict[str, object]:
    return {
        "job_id": str(c.job_id),
        "organization_id": str(c.org_id),
        "kind": str(c.kind),
        "execution_id": str(c.execution_id),
        "attempt": c.attempt_no,
    }


class Worker:
    def __init__(
        self, db: Database, config: WorkerConfig, handlers: Mapping[JobKind, JobHandler]
    ) -> None:
        self.db = db
        self.config = config
        self.handlers = dict(handlers)
        self.kinds = sorted(self.handlers)

    async def run(self, stop: asyncio.Event) -> None:
        """Process jobs until ``stop`` is set."""
        log.info("worker.started", worker_id=self.config.worker_id, kinds=self.kinds)
        if not self.kinds:
            log.warning("worker.no_handlers", worker_id=self.config.worker_id)
            await stop.wait()
        while not stop.is_set():
            try:
                processed = await self.run_once(stop)
            except Exception as exc:  # last resort: one bad job must not stop the worker
                log.error("worker.iteration_failed", error=type(exc).__name__)
                processed = None
            if not processed:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), self.config.poll_interval_s)
        log.info("worker.stopped", worker_id=self.config.worker_id)

    async def run_once(self, stop: asyncio.Event | None = None) -> Outcome | None:
        """Claim and process at most one job; None if there was nothing to do
        (or the claim failed)."""
        try:
            c = await jobs.claim(self.db, self.config.worker_id, self.kinds, self.config.lease_s)
        except TRANSIENT as exc:
            log.warning("job.claim_failed", error=type(exc).__name__)
            return None
        if c is None:
            return None
        return await self.process(c, stop or asyncio.Event())

    async def process(self, c: Claim, stop: asyncio.Event) -> Outcome:
        log.info("job.claimed", **_fields(c))
        lost = asyncio.Event()
        work = asyncio.create_task(self.handlers[c.kind].run(c))
        beat = asyncio.create_task(self._heartbeat(c, lost))
        lost_wait = asyncio.create_task(lost.wait())
        grace = asyncio.create_task(self._grace_after(stop))
        try:
            await asyncio.wait({work, lost_wait, grace}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (beat, lost_wait, grace):
                task.cancel()
        if not work.done():
            work.cancel()
            with contextlib.suppress(BaseException):
                await work
            if lost.is_set():
                log.warning("job.lease_lost", **_fields(c))
                return Outcome.NOT_CURRENT
            outcome = await self._fail(c, RetryableJobError("worker_shutdown"))
        else:
            # Even if the lease was lost meanwhile, finishing is fenced.
            outcome = await self._finish(c, work)
        return outcome

    async def _finish(self, c: Claim, work: asyncio.Task[jobs.Apply | None]) -> Outcome:
        exc = work.exception()
        if exc is None:
            try:
                outcome = await jobs.finish(self.db, c, work.result())
            except JobError as error:  # raised by the Apply callback
                return await self._fail(c, error)
            except Exception as error:
                if _connection_trouble(error):
                    # Nothing was written; the lease expires and the job is retried.
                    log.warning("job.finalise_failed", error=type(error).__name__, **_fields(c))
                    return Outcome.NOT_CURRENT
                # The Apply callback failed (its transaction rolled back, so this
                # execution is still current): retry, keeping only the class name.
                return await self._fail(
                    c, RetryableJobError("unexpected_error", type(error).__name__)
                )
            self._log_outcome(c, outcome)
            return outcome
        if isinstance(exc, JobError):
            return await self._fail(c, exc)
        # Never store or log the message of an unexpected exception: only its class.
        return await self._fail(c, RetryableJobError("unexpected_error", type(exc).__name__))

    async def _fail(self, c: Claim, error: JobError) -> Outcome:
        handler = self.handlers.get(c.kind)
        on_failed = None
        if isinstance(handler, FailureAware):
            aware = handler

            async def on_failed(s: AsyncSession, code: str) -> None:
                await aware.on_failed(c, s, code)

        try:
            outcome = await jobs.fail(
                self.db,
                c,
                error,
                backoff_base_s=self.config.backoff_base_s,
                backoff_max_s=self.config.backoff_max_s,
                on_failed=on_failed,
            )
        except TRANSIENT as exc:
            # The lease will expire and another claim will retry the job.
            log.warning("job.finalise_failed", error=type(exc).__name__, **_fields(c))
            return Outcome.NOT_CURRENT
        self._log_outcome(c, outcome, error.code)
        return outcome

    def _log_outcome(self, c: Claim, outcome: Outcome, code: str | None = None) -> None:
        event = "job.stale_finalise_ignored" if outcome is Outcome.NOT_CURRENT else "job.finished"
        log.info(event, outcome=str(outcome), error_code=code, **_fields(c))

    async def _heartbeat(self, c: Claim, lost: asyncio.Event) -> None:
        # Self-fence: past the last confirmed lease, assume another worker has the job.
        deadline = time.monotonic() + self.config.lease_s
        while True:
            await asyncio.sleep(
                min(self.config.heartbeat_interval_s, max(deadline - time.monotonic(), 0))
            )
            if time.monotonic() >= deadline:
                lost.set()
                return
            started = time.monotonic()
            try:
                renewed = await jobs.heartbeat(self.db, c, self.config.lease_s)
            except TRANSIENT as exc:
                log.warning("job.heartbeat_failed", error=type(exc).__name__, **_fields(c))
                continue
            if renewed is None:
                lost.set()
                return
            deadline = started + self.config.lease_s

    async def _grace_after(self, stop: asyncio.Event) -> None:
        await stop.wait()
        await asyncio.sleep(self.config.shutdown_grace_s)
