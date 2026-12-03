"""Job queue operations (DATA_FLOW.md §4.1-4.2, D-025).

* ``enqueue`` runs in the caller's transaction: the job exists only if the
  caller's domain change commits.
* ``claim`` calls ``core.claim_next_job`` (the only cross-organisation step).
* Everything after the claim is fenced by the execution id: ``heartbeat`` and
  ``finish``/``fail`` lock the job row and act only while that execution is
  still the job's current one. A stale worker gets ``Fence.NOT_CURRENT`` and
  writes nothing, so a repeated or late finalisation is harmless.

None of these hold a transaction open while a handler does I/O: each is one
short transaction.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from app.modules.jobs import repository as repo
from app.modules.jobs.errors import JobError
from app.modules.jobs.kinds import MAX_ATTEMPTS_LIMIT, JobKind

# Domain writes a handler makes as part of a successful finish, inside the
# fenced transaction (so a stale worker's results are never written).
Apply = Callable[[AsyncSession], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Claim:
    job_id: uuid.UUID
    org_id: uuid.UUID
    kind: JobKind
    media_asset_id: uuid.UUID | None
    model_run_chunk_id: uuid.UUID | None
    execution_id: uuid.UUID  # the fencing token
    attempt_no: int
    lease_expires_at: datetime

    @property
    def ctx(self) -> TenantContext:
        """The organisation the worker acts for after the claim (no user)."""
        return TenantContext(self.org_id)


class Fence(StrEnum):
    APPLIED = "applied"  # this execution was current; the change was made
    NOT_CURRENT = "not_current"  # stale or already finalised; nothing written


class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    RESCHEDULED = "rescheduled"  # retryable failure, attempts remain: queued again
    FAILED = "failed"  # permanent failure, or attempts exhausted
    NOT_CURRENT = "not_current"


def backoff_s(attempt_no: int, base_s: float, max_s: float) -> float:
    """Delay before attempt ``attempt_no + 1``: base, 2*base, 4*base ... capped."""
    return float(min(base_s * 2 ** max(attempt_no - 1, 0), max_s))


async def enqueue(
    s: AsyncSession,
    org_id: uuid.UUID,
    kind: JobKind,
    *,
    media_asset_id: uuid.UUID | None = None,
    model_run_chunk_id: uuid.UUID | None = None,
    max_attempts: int,
    available_at: datetime | None = None,
) -> uuid.UUID:
    """Queue a job in the caller's transaction (``s`` must be its tenant
    session). Never commits. Exactly one typed target, matching the kind (the
    database checks it too). Idempotent per (kind, target): an existing job's
    id is returned instead of a second job."""
    if not 1 <= max_attempts <= MAX_ATTEMPTS_LIMIT:
        raise ValueError("max_attempts out of range")
    if kind is JobKind.INFERENCE_CHUNK:
        column, target = "model_run_chunk_id", model_run_chunk_id
        other = media_asset_id
    else:
        column, target = "media_asset_id", media_asset_id
        other = model_run_chunk_id
    if target is None or other is not None:
        raise ValueError(f"{kind} needs exactly its {column} target")
    job_id = await repo.insert_job(s, org_id, kind, column, target, available_at, max_attempts)
    if job_id is None:
        job_id = await repo.find_job(s, org_id, kind, column, target)
    return job_id


async def claim(db: Database, worker_id: str, kinds: list[JobKind], lease_s: int) -> Claim | None:
    """Claim the next due job of ``kinds`` from any organisation, or None."""
    async with db.sessionmaker() as s, s.begin():
        row = await repo.claim(s, worker_id, [str(k) for k in kinds], lease_s)
    if row is None:
        return None
    return Claim(
        job_id=row["job_id"],
        org_id=row["organization_id"],
        kind=JobKind(row["kind"]),
        media_asset_id=row["media_asset_id"],
        model_run_chunk_id=row["model_run_chunk_id"],
        execution_id=row["execution_id"],
        attempt_no=row["attempt_no"],
        lease_expires_at=row["lease_expires_at"],
    )


async def heartbeat(db: Database, c: Claim, lease_s: int) -> datetime | None:
    """Renew the lease; None means this execution is no longer current."""
    async with tenant_session(db, c.ctx) as s:
        return await repo.renew_lease(s, c.org_id, c.job_id, c.execution_id, lease_s)


async def _lock_current(s: AsyncSession, c: Claim) -> dict[str, int] | None:
    row = await repo.lock_job(s, c.org_id, c.job_id)
    if row is None or row["status"] != "running" or row["current_execution_id"] != c.execution_id:
        return None
    return {"attempts": row["attempts"], "max_attempts": row["max_attempts"]}


async def fenced[T](
    db: Database, c: Claim, step: Callable[[AsyncSession], Awaitable[T]]
) -> tuple[Fence, T | None]:
    """Run ``step`` in a short tenant transaction while this execution is still
    current, without finalising the job: for a handler that must commit a
    decision before its I/O (media expiry marks the asset before deleting).
    ``(Fence.NOT_CURRENT, None)`` if the execution is stale; nothing is run."""
    async with tenant_session(db, c.ctx) as s:
        if await _lock_current(s, c) is None:
            return Fence.NOT_CURRENT, None
        return Fence.APPLIED, await step(s)


async def finish(db: Database, c: Claim, apply: Apply | None = None) -> Outcome:
    """Succeed the job, writing ``apply``'s domain changes in the same fenced
    transaction."""
    async with tenant_session(db, c.ctx) as s:
        if await _lock_current(s, c) is None:
            return Outcome.NOT_CURRENT
        if apply is not None:
            await apply(s)
        await repo.close_execution(s, c.org_id, c.execution_id, "succeeded")
        await repo.close_job(s, c.org_id, c.job_id, "succeeded")
    return Outcome.SUCCEEDED


async def fail(
    db: Database,
    c: Claim,
    error: JobError,
    *,
    backoff_base_s: float,
    backoff_max_s: float,
    on_failed: Callable[[AsyncSession, str], Awaitable[None]] | None = None,
) -> Outcome:
    """Record a failed attempt: queue again after a backoff while attempts
    remain and the error is retryable, otherwise fail the job. When the job
    fails for good, ``on_failed(session, code)`` writes the domain's side of
    it in the same fenced transaction (an inference chunk fails its inputs)."""
    async with tenant_session(db, c.ctx) as s:
        job = await _lock_current(s, c)
        if job is None:
            return Outcome.NOT_CURRENT
        await repo.close_execution(s, c.org_id, c.execution_id, "failed", error.code, error.detail)
        if error.retryable and job["attempts"] < job["max_attempts"]:
            delay = backoff_s(c.attempt_no, backoff_base_s, backoff_max_s)
            await repo.requeue_job(s, c.org_id, c.job_id, delay, error.code, error.detail)
            return Outcome.RESCHEDULED
        code = error.code if not error.retryable else "attempts_exhausted"
        await repo.close_job(
            s, c.org_id, c.job_id, "failed", error_code=code, error_detail=error.detail
        )
        if on_failed is not None:
            await on_failed(s, code)
    return Outcome.FAILED


async def cancel(s: AsyncSession, org_id: uuid.UUID, job_id: uuid.UUID) -> str | None:
    """Cancel a queued or running job in the caller's transaction. A running
    execution is closed as ``cancelled``, which fences its worker out. Returns
    the job's status afterwards (None if no such job in this organisation);
    a finished job is left as it is."""
    row = await repo.lock_job(s, org_id, job_id)
    if row is None:
        return None
    if row["status"] not in ("queued", "running"):
        status: str = row["status"]
        return status
    if row["current_execution_id"] is not None:
        await repo.close_execution(s, org_id, row["current_execution_id"], "cancelled")
    await repo.close_job(s, org_id, job_id, "cancelled")
    return "cancelled"
