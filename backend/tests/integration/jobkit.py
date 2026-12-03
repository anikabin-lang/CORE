"""Helpers for the job-queue tests: everything as ``core_app``.

Jobs from earlier tests can still be due, so tests that claim start from
``drained`` (claim everything due through the real function and cancel it).
Jobs a test does not want claimed are queued far in the future.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from app.modules.jobs import service as jobs
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Claim
from tests.integration.rlskit import Tenant

ALL_KINDS = list(JobKind)
LEASE_S = 30
FAR_FUTURE = datetime(2100, 1, 1, tzinfo=UTC)


async def add_media(db: Database, tenant: Tenant, count: int = 1) -> list[uuid.UUID]:
    """More media assets on the tenant's open inspection (one job per kind and asset)."""
    ids = [uuid.uuid7() for _ in range(count)]
    async with tenant_session(db, TenantContext(tenant.org)) as s:
        for media_id in ids:
            await s.execute(
                text(
                    "INSERT INTO core.media_asset (id, organization_id, inspection_id, kind, "
                    "storage_key, content_type, byte_size, upload_expires_at) VALUES (:id, :org, "
                    ":inspection, 'image', :key, 'image/jpeg', 10, now() + interval '1 day')"
                ),
                {
                    "id": media_id,
                    "org": tenant.org,
                    "inspection": tenant.domain["inspection"],
                    "key": f"orgs/{tenant.org}/media/{media_id}/original.jpg",
                },
            )
    return ids


async def enqueue(
    db: Database,
    tenant: Tenant,
    media_id: uuid.UUID | None = None,
    *,
    kind: JobKind = JobKind.MEDIA_RENDITION,
    available_at: datetime | None = None,
    max_attempts: int = 3,
) -> uuid.UUID:
    if media_id is None:
        (media_id,) = await add_media(db, tenant)
    async with tenant_session(db, TenantContext(tenant.org)) as s:
        return await jobs.enqueue(
            s,
            tenant.org,
            kind,
            media_asset_id=media_id,
            max_attempts=max_attempts,
            available_at=available_at,
        )


async def claim(db: Database, worker: str = "worker-a", lease_s: int = LEASE_S) -> Claim | None:
    return await jobs.claim(db, worker, ALL_KINDS, lease_s)


async def drain(db: Database) -> None:
    while (c := await claim(db, "drain")) is not None:
        async with tenant_session(db, c.ctx) as s:
            await jobs.cancel(s, c.org_id, c.job_id)


@pytest.fixture
async def drained(app_db: Database) -> Database:
    await drain(app_db)
    return app_db


async def job_row(db: Database, org: uuid.UUID, job_id: uuid.UUID) -> Any:
    async with tenant_session(db, TenantContext(org)) as s:
        return (
            await s.execute(
                text(
                    "SELECT *, extract(epoch FROM available_at - now()) AS due_in_s, "
                    "extract(epoch FROM lease_expires_at - now()) AS lease_left_s "
                    "FROM core.job WHERE id = :id"
                ),
                {"id": job_id},
            )
        ).one()


async def executions(db: Database, org: uuid.UUID, job_id: uuid.UUID) -> list[Any]:
    async with tenant_session(db, TenantContext(org)) as s:
        return list(
            (
                await s.execute(
                    text("SELECT * FROM core.job_execution WHERE job_id = :id ORDER BY attempt_no"),
                    {"id": job_id},
                )
            ).all()
        )


async def expire_lease(db: Database, org: uuid.UUID, job_id: uuid.UUID) -> None:
    """Make a running job's lease look expired (instead of sleeping)."""
    async with tenant_session(db, TenantContext(org)) as s:
        await s.execute(
            text(
                "UPDATE core.job SET lease_expires_at = now() - interval '1 second' "
                "WHERE id = :id AND status = 'running'"
            ),
            {"id": job_id},
        )


async def make_due(db: Database, org: uuid.UUID, job_id: uuid.UUID) -> None:
    async with tenant_session(db, TenantContext(org)) as s:
        await s.execute(
            text("UPDATE core.job SET available_at = now() WHERE id = :id"), {"id": job_id}
        )


def marker(label: str) -> jobs.Apply:
    """A domain write made by a finishing worker (an audit row tagged ``label``)."""

    async def apply(s: Any) -> None:
        org = (await s.execute(text("SELECT core.current_org_id()"))).scalar_one()
        await s.execute(
            text(
                "INSERT INTO core.audit_event (organization_id, action, entity_type, entity_id, "
                "changes) VALUES (:org, 'job.test_marker', 'job_marker', :id, "
                "jsonb_build_object('label', CAST(:label AS text)))"
            ),
            {"org": org, "id": uuid.uuid7(), "label": label},
        )

    return apply


async def markers(db: Database, org: uuid.UUID) -> list[str]:
    async with tenant_session(db, TenantContext(org)) as s:
        rows = await s.execute(
            text(
                "SELECT changes->>'label' FROM core.audit_event "
                "WHERE entity_type = 'job_marker' ORDER BY id"
            )
        )
        return [r[0] for r in rows]


def soon(seconds: float) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)
