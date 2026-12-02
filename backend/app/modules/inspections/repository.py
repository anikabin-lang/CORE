"""SQL for inspections and media metadata (tenant-scoped, see places)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

_INSPECTION = (
    "id, context, pre_demolition_survey_id AS survey_id, incoming_load_id AS load_id, level, "
    "zone_or_room, location_note, status, completed_at, voided_at, void_reason, created_by, "
    "created_at, updated_at"
)
_MEDIA = (
    "id, inspection_id, incoming_load_id AS load_id, kind, original_filename, content_type, "
    "byte_size, status, width, height, duration_ms, captured_at, uploaded_by, created_at"
)


async def _one(s: AsyncSession, sql: str, params: dict[str, Any]) -> RowMapping | None:
    return (await s.execute(text(sql), params)).mappings().first()


async def insert_inspection(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    row = await _one(
        s,
        "INSERT INTO core.inspection (id, organization_id, context, pre_demolition_survey_id, "
        "incoming_load_id, level, zone_or_room, location_note, created_by) VALUES (:id, :org, "
        ":context, :survey_id, :load_id, :level, :zone_or_room, :location_note, :created_by) "
        f"RETURNING {_INSPECTION}",
        {"org": org, **values},
    )
    assert row is not None
    return row


async def get_inspection(
    s: AsyncSession, org: uuid.UUID, inspection_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_INSPECTION} FROM core.inspection WHERE organization_id = :org AND id = :id"
        + (" FOR UPDATE" if lock else ""),
        {"org": org, "id": inspection_id},
    )


async def lock_open_inspection(
    s: AsyncSession, org: uuid.UUID, inspection_id: uuid.UUID
) -> RowMapping | None:
    """The inspection, locked against status changes until the transaction
    ends. Callers adding work to an inspection (media now, model runs in
    Task 08) check ``status == 'open'`` on the returned row."""
    return await get_inspection(s, org, inspection_id, lock=True)


async def list_inspections(
    s: AsyncSession,
    org: uuid.UUID,
    *,
    survey_id: uuid.UUID | None,
    load_id: uuid.UUID | None,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[RowMapping]:
    rows = await s.execute(
        text(
            f"SELECT {_INSPECTION} FROM core.inspection WHERE organization_id = :org "
            "AND (CAST(:survey AS uuid) IS NULL OR pre_demolition_survey_id = :survey) "
            "AND (CAST(:load AS uuid) IS NULL OR incoming_load_id = :load) "
            "AND (CAST(:status AS text) IS NULL OR status = :status) "
            "AND (CAST(:cursor AS uuid) IS NULL OR id < CAST(:cursor AS uuid)) "
            "ORDER BY id DESC LIMIT :limit"
        ),
        {
            "org": org,
            "survey": survey_id,
            "load": load_id,
            "status": status,
            "cursor": cursor,
            "limit": limit + 1,
        },
    )
    return list(rows.mappings().all())


async def close_inspection(
    s: AsyncSession, org: uuid.UUID, inspection_id: uuid.UUID, status: str, void_reason: str | None
) -> RowMapping:
    row = await _one(
        s,
        "UPDATE core.inspection SET status = :status, "
        "completed_at = CASE WHEN :status = 'completed' THEN now() END, "
        "voided_at = CASE WHEN :status = 'void' THEN now() END, "
        "void_reason = :reason, updated_at = now() "
        f"WHERE organization_id = :org AND id = :id RETURNING {_INSPECTION}",
        {"org": org, "id": inspection_id, "status": status, "reason": void_reason},
    )
    assert row is not None
    return row


# ---------------------------------------------------------------------- media


async def insert_media(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    row = await _one(
        s,
        "INSERT INTO core.media_asset (id, organization_id, inspection_id, incoming_load_id, "
        "kind, storage_key, original_filename, content_type, byte_size, captured_at, uploaded_by) "
        "VALUES (:id, :org, :inspection_id, :load_id, :kind, :storage_key, :original_filename, "
        f":content_type, :byte_size, :captured_at, :uploaded_by) RETURNING {_MEDIA}",
        {"org": org, **values},
    )
    assert row is not None
    return row


async def get_media(s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_MEDIA} FROM core.media_asset WHERE organization_id = :org AND id = :id",
        {"org": org, "id": media_id},
    )


async def list_media(
    s: AsyncSession,
    org: uuid.UUID,
    *,
    inspection_id: uuid.UUID | None,
    load_id: uuid.UUID | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[RowMapping]:
    rows = await s.execute(
        text(
            f"SELECT {_MEDIA} FROM core.media_asset WHERE organization_id = :org "
            "AND (CAST(:inspection AS uuid) IS NULL OR inspection_id = :inspection) "
            "AND (CAST(:load AS uuid) IS NULL OR incoming_load_id = :load) "
            "AND status <> 'deleted' "
            "AND (CAST(:cursor AS uuid) IS NULL OR id < CAST(:cursor AS uuid)) "
            "ORDER BY id DESC LIMIT :limit"
        ),
        {
            "org": org,
            "inspection": inspection_id,
            "load": load_id,
            "cursor": cursor,
            "limit": limit + 1,
        },
    )
    return list(rows.mappings().all())
