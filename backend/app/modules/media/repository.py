"""SQL for media assets. Every statement runs in a tenant session (RLS)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

# Reads report a rendition job that failed for good (retries exhausted, or a
# lease lost on the last attempt, where no handler code runs) as a failed
# processing status, even though the asset row still says ``queued``.
_READ = """
SELECT m.id, m.inspection_id, m.incoming_load_id AS load_id, m.kind, m.original_filename,
       m.content_type, m.byte_size, m.status, m.sha256, m.rejection_code,
       m.upload_expires_at, m.verified_at, m.width, m.height, m.duration_ms, m.captured_at,
       m.parent_media_id, m.frame_index, m.frame_timestamp_ms,
       (SELECT count(*) FROM core.media_asset c
         WHERE c.organization_id = m.organization_id
           AND c.parent_media_id = m.id
           AND c.status = 'uploaded') AS frame_count,
       CASE WHEN m.processing_status = 'queued' AND j.status = 'failed' THEN 'failed'
            ELSE m.processing_status END AS processing_status,
       CASE WHEN m.processing_status = 'queued' AND j.status = 'failed'
            THEN coalesce(j.last_error_code, 'processing_failed')
            ELSE m.processing_error_code END AS processing_error_code,
       m.rendition_width AS preview_width, m.rendition_height AS preview_height,
       m.thumbnail_width, m.thumbnail_height, m.storage_key, m.rendition_key AS preview_key,
       m.thumbnail_key, m.uploaded_by, m.created_at
  FROM core.media_asset AS m
  LEFT JOIN core.job AS j
    ON j.organization_id = m.organization_id
   AND j.kind IN ('media_rendition', 'video_frames')
   AND j.media_asset_id = m.id
"""

# What the upload flow needs, locked or not.
_STATE = (
    "id, organization_id, inspection_id, original_filename, uploaded_by, kind, content_type, "
    "byte_size, storage_key, status, sha256, upload_expires_at, multipart_upload_id, "
    "multipart_part_size, objects_removed_at, processing_status, rendition_key, thumbnail_key"
)


async def _one(s: AsyncSession, sql: str, params: dict[str, Any]) -> RowMapping | None:
    return (await s.execute(text(sql), params)).mappings().first()


async def insert(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    row = await _one(
        s,
        "INSERT INTO core.media_asset (id, organization_id, inspection_id, incoming_load_id, "
        "kind, storage_key, original_filename, content_type, byte_size, captured_at, "
        "uploaded_by, upload_expires_at) VALUES (:id, :org, :inspection_id, :load_id, :kind, "
        ":storage_key, :original_filename, :content_type, :byte_size, :captured_at, "
        ":uploaded_by, now() + make_interval(secs => :window_s)) "
        f"RETURNING {_STATE}",
        {"org": org, **values},
    )
    assert row is not None
    return row


async def get(s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID) -> RowMapping | None:
    return await _one(
        s, _READ + " WHERE m.organization_id = :org AND m.id = :id", {"org": org, "id": media_id}
    )


async def get_many(s: AsyncSession, org: uuid.UUID, ids: list[uuid.UUID]) -> list[RowMapping]:
    rows = await s.execute(
        text(_READ + " WHERE m.organization_id = :org AND m.id = ANY(:ids) ORDER BY m.id"),
        {"org": org, "ids": ids},
    )
    return list(rows.mappings())


async def list_for_owner(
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
            _READ + " WHERE m.organization_id = :org "
            "AND (CAST(:inspection AS uuid) IS NULL OR m.inspection_id = :inspection) "
            "AND (CAST(:load AS uuid) IS NULL OR m.incoming_load_id = :load) "
            "AND m.status <> 'deleted' "
            "AND (CAST(:cursor AS uuid) IS NULL OR m.id < CAST(:cursor AS uuid)) "
            "ORDER BY m.id DESC LIMIT :limit"
        ),
        {
            "org": org,
            "inspection": inspection_id,
            "load": load_id,
            "cursor": cursor,
            "limit": limit + 1,
        },
    )
    return list(rows.mappings())


async def state(
    s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_STATE} FROM core.media_asset WHERE organization_id = :org AND id = :id"
        + (" FOR UPDATE" if lock else ""),
        {"org": org, "id": media_id},
    )


async def states(s: AsyncSession, org: uuid.UUID, ids: list[uuid.UUID]) -> list[RowMapping]:
    rows = await s.execute(
        text(
            f"SELECT {_STATE}, now() AS db_now FROM core.media_asset "
            "WHERE organization_id = :org AND id = ANY(:ids) ORDER BY id"
        ),
        {"org": org, "ids": ids},
    )
    return list(rows.mappings())


async def set_multipart(
    s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID, upload_id: str, part_size: int
) -> str | None:
    """Record the multipart upload unless one is already recorded; returns the
    upload id now on the asset (another request's, if it won)."""
    await s.execute(
        text(
            "UPDATE core.media_asset SET multipart_upload_id = :upload, "
            "multipart_part_size = :part_size, updated_at = now() "
            "WHERE organization_id = :org AND id = :id AND status = 'pending' "
            "AND multipart_upload_id IS NULL"
        ),
        {"org": org, "id": media_id, "upload": upload_id, "part_size": part_size},
    )
    row = await state(s, org, media_id, lock=True)
    return None if row is None else row["multipart_upload_id"]


async def mark_uploaded(
    s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID, sha256: bytes, processing_status: str
) -> None:
    await s.execute(
        text(
            "UPDATE core.media_asset SET status = 'uploaded', sha256 = :sha, verified_at = now(), "
            "processing_status = :processing, updated_at = now() "
            "WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": media_id, "sha": sha256, "processing": processing_status},
    )


async def set_status(
    s: AsyncSession,
    org: uuid.UUID,
    media_id: uuid.UUID,
    status: str,
    rejection_code: str | None = None,
) -> None:
    await s.execute(
        text(
            "UPDATE core.media_asset SET status = :status, rejection_code = :code, "
            "updated_at = now() WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": media_id, "status": status, "code": rejection_code},
    )


async def mark_objects_removed(s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID) -> bool:
    result = await s.execute(
        text(
            "UPDATE core.media_asset SET objects_removed_at = now(), updated_at = now() "
            "WHERE organization_id = :org AND id = :id "
            "AND status IN ('expired', 'rejected', 'cancelled') AND objects_removed_at IS NULL "
            "RETURNING id"
        ),
        {"org": org, "id": media_id},
    )
    return result.first() is not None


async def record_rendition(
    s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID, values: dict[str, Any]
) -> bool:
    """Make one execution's outputs authoritative (runs in the fenced finish)."""
    result = await s.execute(
        text(
            "UPDATE core.media_asset SET width = :width, height = :height, "
            "captured_at = coalesce(captured_at, :captured_at), "
            "gps_lat = :gps_lat, gps_lon = :gps_lon, "
            "rendition_key = :preview_key, rendition_sha256 = :preview_sha256, "
            "rendition_width = :preview_width, rendition_height = :preview_height, "
            "thumbnail_key = :thumbnail_key, thumbnail_sha256 = :thumbnail_sha256, "
            "thumbnail_width = :thumbnail_width, thumbnail_height = :thumbnail_height, "
            "rendition_version = :rendition_version, "
            "processing_status = 'succeeded', processing_error_code = NULL, "
            "processed_at = now(), updated_at = now() "
            "WHERE organization_id = :org AND id = :id AND status = 'uploaded' "
            "AND processing_status = 'queued' RETURNING id"
        ),
        {"org": org, "id": media_id, **values},
    )
    return result.first() is not None


async def record_processing(
    s: AsyncSession, org: uuid.UUID, media_id: uuid.UUID, status: str, code: str | None
) -> bool:
    result = await s.execute(
        text(
            "UPDATE core.media_asset SET processing_status = :status, "
            "processing_error_code = :code, processed_at = now(), updated_at = now() "
            "WHERE organization_id = :org AND id = :id AND status = 'uploaded' "
            "AND processing_status = 'queued' RETURNING id"
        ),
        {"org": org, "id": media_id, "status": status, "code": code},
    )
    return result.first() is not None


async def record_video_frames(
    s: AsyncSession,
    org: uuid.UUID,
    media_id: uuid.UUID,
    parent_values: dict[str, Any],
    frames: list[dict[str, Any]],
) -> bool:
    """Record parent video metadata + extracted child frame assets inside a fenced transaction."""
    updated = await s.execute(
        text(
            "UPDATE core.media_asset SET width = :width, height = :height, "
            "duration_ms = :duration_ms, thumbnail_key = :thumbnail_key, "
            "thumbnail_sha256 = :thumbnail_sha256, thumbnail_width = :thumbnail_width, "
            "thumbnail_height = :thumbnail_height, processing_status = 'succeeded', "
            "processing_error_code = NULL, processed_at = now(), updated_at = now() "
            "WHERE organization_id = :org AND id = :id AND status = 'uploaded' "
            "AND processing_status = 'queued' RETURNING id"
        ),
        {"org": org, "id": media_id, **parent_values},
    )
    if updated.first() is None:
        return False

    for frame in frames:
        await s.execute(
            text(
                "INSERT INTO core.media_asset (id, organization_id, inspection_id, "
                "incoming_load_id, kind, storage_key, original_filename, content_type, byte_size, "
                "sha256, width, height, status, verified_at, processing_status, processed_at, "
                "rendition_key, rendition_sha256, rendition_width, rendition_height, "
                "rendition_version, thumbnail_key, thumbnail_sha256, thumbnail_width, "
                "thumbnail_height, parent_media_id, frame_index, frame_timestamp_ms, "
                "uploaded_by) "
                "VALUES (:id, :org, :inspection_id, NULL, 'image', :storage_key, "
                ":original_filename, 'image/jpeg', :byte_size, :sha256, :width, :height, "
                "'uploaded', now(), 'succeeded', now(), :rendition_key, :rendition_sha256, "
                ":rendition_width, :rendition_height, :rendition_version, :thumbnail_key, "
                ":thumbnail_sha256, :thumbnail_width, :thumbnail_height, :parent_media_id, "
                ":frame_index, :frame_timestamp_ms, :uploaded_by) "
                "ON CONFLICT (organization_id, parent_media_id, frame_index) "
                "WHERE parent_media_id IS NOT NULL DO NOTHING"
            ),
            {"org": org, "parent_media_id": media_id, **frame},
        )
    return True


async def store_gps_allowed(s: AsyncSession, org: uuid.UUID) -> bool:
    """``organization.settings.store_gps`` (default false, FILE_STORAGE §7)."""
    row = await _one(
        s,
        "SELECT coalesce((settings ->> 'store_gps')::boolean, false) AS allowed "
        "FROM core.organization WHERE id = :org",
        {"org": org},
    )
    return bool(row and row["allowed"])
