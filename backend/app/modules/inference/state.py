"""Chunk, input and run state changes shared by the API and the worker
(DATA_FLOW.md §4.3-4.5).

All of these run inside a caller's tenant transaction and are idempotent.
Lock order, everywhere: **job → chunk → run**. The worker's fenced finish
locks the job first; ``cancel_queued`` locks jobs (in id order) before any
chunk or run, so a cancel and a finalise can never deadlock.

Rollup (``rollup``), once every input is final, in this order:

1. all inputs ``succeeded`` → ``succeeded`` (even if a cancel came too late);
2. some ``succeeded``, others ``failed``/``cancelled`` → ``partially_succeeded``;
3. none succeeded and a cancel was requested → ``cancelled``;
4. none succeeded, no cancel → ``failed``.

Before that the run is ``queued`` (no chunk started) or ``running``.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.logging import get_logger
from app.core.tenancy import TenantContext
from app.modules.inference import repository as repo
from app.modules.jobs import repository as jobs_repo
from app.modules.jobs import service as jobs

log = get_logger("app.inference")


def terminal_status(counts: dict[str, int], cancel_requested: bool) -> str | None:
    """The run's final status, or None while any input is pending."""
    if counts.get("pending", 0):
        return None
    succeeded = counts.get("succeeded", 0)
    total = sum(counts.values())
    if succeeded and succeeded == total:
        return "succeeded"
    if succeeded:
        return "partially_succeeded"
    return "cancelled" if cancel_requested else "failed"


async def rollup(
    s: AsyncSession, ctx: TenantContext, run_id: uuid.UUID, *, request_id: str | None = None
) -> str:
    """Lock the run and recalculate its status. Terminal runs never change."""
    run = await repo.get_run(s, ctx.org_id, run_id, lock=True)
    assert run is not None
    if run["status"] in repo.FINAL_RUN:
        status: str = run["status"]
        return status
    counts = (await repo.input_counts(s, ctx.org_id, [run_id])).get(run_id, {})
    final = terminal_status(counts, run["cancel_requested_at"] is not None)
    if final is None:
        started = run["status"] == "running" or await repo.any_chunk_started(s, ctx.org_id, run_id)
        status = "running" if started else "queued"
        if status != run["status"]:
            await repo.set_run_status(s, ctx.org_id, run_id, status, None)
        return status
    error = await repo.first_error(s, ctx.org_id, run_id) if final != "succeeded" else None
    await repo.set_run_status(s, ctx.org_id, run_id, final, error)
    await record_audit(
        s,
        ctx,
        action="model_run.finished",
        entity_type="model_run",
        entity_id=run_id,
        changes={"status_from": run["status"], "status_to": final, "inputs": counts},
        request_id=request_id,
    )
    log.info("model_run.finished", model_run_id=str(run_id), status=final, inputs=counts)
    return final


async def fail_chunk(
    s: AsyncSession, ctx: TenantContext, chunk_id: uuid.UUID, error_code: str
) -> None:
    """The chunk's job failed for good: fail the chunk and its pending inputs.
    Results already recorded are kept. Idempotent."""
    chunk = await repo.get_chunk(s, ctx.org_id, chunk_id, lock=True)
    if chunk is None or chunk["status"] in repo.FINAL_CHUNK:
        return
    await repo.end_chunk(s, ctx.org_id, chunk_id, "failed", error_code)
    log.warning("model_run_chunk.failed", chunk_id=str(chunk_id), error_code=error_code)
    await rollup(s, ctx, chunk["model_run_id"])


async def cancel_chunk(
    s: AsyncSession, ctx: TenantContext, chunk_id: uuid.UUID, *, roll_up: bool = True
) -> None:
    chunk = await repo.get_chunk(s, ctx.org_id, chunk_id, lock=True)
    if chunk is None or chunk["status"] in repo.FINAL_CHUNK:
        return
    await repo.end_chunk(s, ctx.org_id, chunk_id, "cancelled", None)
    if roll_up:
        await rollup(s, ctx, chunk["model_run_id"])


async def cancel_queued(s: AsyncSession, ctx: TenantContext, run_id: uuid.UUID) -> int:
    """Cancel every chunk whose job is still queued (jobs locked first, in id
    order). Running jobs are left to finish: their work is under way, and
    their results are kept (DATA_FLOW §4.5). Returns how many were cancelled.
    The caller then locks the run, records the request and rolls it up once
    (rolling up here, before ``cancel_requested_at`` is set, would call a
    fully cancelled run ``failed``)."""
    cancelled = 0
    for row in await repo.chunk_jobs(s, ctx.org_id, run_id):
        job = await jobs_repo.lock_job(s, ctx.org_id, row["job_id"])
        if job is None or job["status"] != "queued":
            continue
        await jobs.cancel(s, ctx.org_id, row["job_id"])
        await cancel_chunk(s, ctx, row["chunk_id"], roll_up=False)
        cancelled += 1
    return cancelled


async def reconcile(s: AsyncSession, ctx: TenantContext, run_id: uuid.UUID) -> None:
    """Bring chunks in line with jobs that ended without the worker's handler
    (the claim function fails a job whose lease expired on its last attempt;
    it has no access to model runs). Idempotent; called on reads and writes
    of a run that is not final yet."""
    for row in await repo.chunk_jobs(s, ctx.org_id, run_id):
        if row["chunk_status"] in repo.FINAL_CHUNK:
            continue
        if row["job_status"] == "failed":
            await fail_chunk(s, ctx, row["chunk_id"], row["last_error_code"] or "job_failed")
        elif row["job_status"] == "cancelled":
            await cancel_chunk(s, ctx, row["chunk_id"])
