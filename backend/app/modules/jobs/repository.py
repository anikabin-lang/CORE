"""SQL for the job queue. Values are always bound parameters.

Every statement but the claim runs in a ``tenant_session`` (RLS scopes it to
the job's organisation); the claim runs with no tenant context and sees other
organisations only through ``core.claim_next_job``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, TEXT
from sqlalchemy.ext.asyncio import AsyncSession

_CLAIM = text(
    "SELECT job_id, organization_id, kind, media_asset_id, model_run_chunk_id, execution_id, "
    "attempt_no, lease_expires_at FROM core.claim_next_job(:worker_id, :kinds, :lease_s)"
).bindparams(bindparam("kinds", type_=ARRAY(TEXT)))


async def claim(
    s: AsyncSession, worker_id: str, kinds: list[str], lease_s: int
) -> RowMapping | None:
    result = await s.execute(_CLAIM, {"worker_id": worker_id, "kinds": kinds, "lease_s": lease_s})
    return result.mappings().first()


# Each typed target has its own partial unique index (one job per target and kind).
_CONFLICT = {
    "media_asset_id": "(organization_id, kind, media_asset_id) WHERE media_asset_id IS NOT NULL",
    "model_run_chunk_id": "(organization_id, model_run_chunk_id) "
    "WHERE model_run_chunk_id IS NOT NULL",
}


async def insert_job(
    s: AsyncSession,
    org_id: uuid.UUID,
    kind: str,
    target_column: str,
    target_id: uuid.UUID,
    available_at: datetime | None,
    max_attempts: int,
) -> uuid.UUID | None:
    """Insert a queued job; None when this kind already exists for the target."""
    conflict = _CONFLICT[target_column]  # a fixed column name, never user input
    result = await s.execute(
        text(
            f"INSERT INTO core.job (id, organization_id, kind, {target_column}, available_at, "
            "max_attempts) VALUES (:id, :org, :kind, :target, coalesce(:available_at, now()), "
            f"CAST(:max_attempts AS integer)) ON CONFLICT {conflict} DO NOTHING RETURNING id"
        ),
        {
            "id": uuid.uuid7(),
            "org": org_id,
            "kind": kind,
            "target": target_id,
            "available_at": available_at,
            "max_attempts": max_attempts,
        },
    )
    value: uuid.UUID | None = result.scalar_one_or_none()
    return value


async def find_job(
    s: AsyncSession, org_id: uuid.UUID, kind: str, target_column: str, target_id: uuid.UUID
) -> uuid.UUID:
    assert target_column in _CONFLICT
    result = await s.execute(
        text(
            "SELECT id FROM core.job WHERE organization_id = :org AND kind = :kind "
            f"AND {target_column} = :target"
        ),
        {"org": org_id, "kind": kind, "target": target_id},
    )
    value: uuid.UUID = result.scalar_one()
    return value


async def lock_job(s: AsyncSession, org_id: uuid.UUID, job_id: uuid.UUID) -> RowMapping | None:
    result = await s.execute(
        text(
            "SELECT id, status, attempts, max_attempts, current_execution_id FROM core.job "
            "WHERE organization_id = :org AND id = :id FOR UPDATE"
        ),
        {"org": org_id, "id": job_id},
    )
    return result.mappings().first()


async def renew_lease(
    s: AsyncSession, org_id: uuid.UUID, job_id: uuid.UUID, execution_id: uuid.UUID, lease_s: int
) -> datetime | None:
    """Extend the lease only while ``execution_id`` is still the current one."""
    result = await s.execute(
        text(
            "UPDATE core.job SET lease_expires_at = now() + make_interval(secs => :lease), "
            "updated_at = now() "
            "WHERE organization_id = :org AND id = :id AND status = 'running' "
            "AND current_execution_id = :execution RETURNING lease_expires_at"
        ),
        {"org": org_id, "id": job_id, "execution": execution_id, "lease": lease_s},
    )
    expires: datetime | None = result.scalar_one_or_none()
    if expires is not None:
        await s.execute(
            text(
                "UPDATE core.job_execution SET heartbeat_at = now() "
                "WHERE organization_id = :org AND id = :execution AND status = 'running'"
            ),
            {"org": org_id, "execution": execution_id},
        )
    return expires


async def close_job(
    s: AsyncSession,
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    status: str,
    *,
    error_code: str | None = None,
    error_detail: str | None = None,
) -> None:
    """Move a locked job to a final status, clearing its lease. An error, if
    given, replaces the last one; success keeps the last error for history."""
    params = {"org": org_id, "id": job_id, "status": status}
    errors = ""
    if error_code is not None:
        errors = "last_error_code = :code, last_error_detail = :detail, "
        params |= {"code": error_code, "detail": error_detail}
    await s.execute(
        text(
            "UPDATE core.job SET status = :status, current_execution_id = NULL, "
            f"lease_expires_at = NULL, {errors}finished_at = now(), updated_at = now() "
            "WHERE organization_id = :org AND id = :id"
        ),
        params,
    )


async def requeue_job(
    s: AsyncSession,
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    delay_s: float,
    error_code: str,
    error_detail: str | None,
) -> None:
    await s.execute(
        text(
            "UPDATE core.job SET status = 'queued', current_execution_id = NULL, "
            "lease_expires_at = NULL, available_at = now() + make_interval(secs => :delay), "
            "last_error_code = :code, last_error_detail = :detail, updated_at = now() "
            "WHERE organization_id = :org AND id = :id"
        ),
        {"org": org_id, "id": job_id, "delay": delay_s, "code": error_code, "detail": error_detail},
    )


async def close_execution(
    s: AsyncSession,
    org_id: uuid.UUID,
    execution_id: uuid.UUID,
    status: str,
    error_code: str | None = None,
    error_detail: str | None = None,
) -> None:
    await s.execute(
        text(
            "UPDATE core.job_execution SET status = :status, finished_at = now(), "
            "error_code = :code, error_detail = :detail "
            "WHERE organization_id = :org AND id = :id AND status = 'running'"
        ),
        {
            "org": org_id,
            "id": execution_id,
            "status": status,
            "code": error_code,
            "detail": error_detail,
        },
    )
