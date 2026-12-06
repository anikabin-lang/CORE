"""Worker handlers for the media job kinds (D-025, D-026).

Both follow the Task 06 rules: no transaction is open during storage I/O or
image work, and domain results are written only by the ``Apply`` callback that
the worker runs inside the fenced finishing transaction. A stale execution
therefore never changes an asset.

**media_pending_expiry** (due when the upload window closes):

1. A short fenced transaction locks the asset. ``pending`` becomes ``expired``
   (irrevocably: completion locks the same row and accepts only ``pending``).
   ``expired``, ``rejected`` and ``cancelled`` assets whose objects are not yet
   removed are cleaned too. ``uploaded`` (or anything else): nothing to do.
2. No transaction: abort unfinished multipart uploads for the asset's key and
   delete the object. Missing is fine. A storage failure is retried with
   backoff (``storage_unavailable``).
3. Apply: ``objects_removed_at = now()``.

**media_rendition** (queued when an image upload completes):

1. Read the asset. Only an ``uploaded`` asset whose processing is ``queued``
   is processed (a repeated job does nothing).
2. No transaction: read the original, check its SHA-256 against the verified
   one, render (``renditions.render``) and write the preview and thumbnail
   under ``.../renditions/{execution_id}/``. A storage failure is retried.
3. Apply: record the keys, sizes and hashes; ``processing_status =
   succeeded``. A file that cannot be rendered is a handled outcome: the
   apply records ``failed`` with a code and the job succeeds.
"""

from __future__ import annotations

import hashlib
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.config import Settings
from app.core.db import Database
from app.core.logging import get_logger
from app.core.storage import ObjectMissing, ObjectStorage, StorageError
from app.core.tenancy import tenant_session
from app.modules.jobs import service as jobs
from app.modules.jobs.errors import RetryableJobError
from app.modules.jobs.service import Apply, Claim, Fence
from app.modules.media import repository as repo
from app.modules.media.policy import RENDERABLE, VIDEO_TYPES, original_key, rendition_prefix
from app.modules.media.renditions import (
    RENDITION_VERSION,
    Options,
    ProcessingFailed,
    register_heif,
    render,
)
from app.modules.media.service import remove_upload_objects
from app.modules.media.video import (
    VideoProcessingError,
    VideoToolUnavailable,
    extract_frames,
    probe_video,
)

log = get_logger("app.media")

_CLEANUP = ("expired", "rejected", "cancelled")


def _asset(c: Claim) -> uuid.UUID:
    assert c.media_asset_id is not None, "media jobs always target a media asset"
    return c.media_asset_id


def _storage_error(exc: StorageError) -> RetryableJobError:
    return RetryableJobError("storage_unavailable", str(exc)[:100] or None)


class PendingExpiryHandler:
    def __init__(self, db: Database, storage: ObjectStorage) -> None:
        self.db = db
        self.storage = storage

    async def run(self, c: Claim) -> Apply | None:
        media_id = _asset(c)

        async def decide(s: AsyncSession) -> str | None:
            row = await repo.state(s, c.org_id, media_id, lock=True)
            if row is None:
                return None
            if row["status"] == "pending":
                await repo.set_status(s, c.org_id, media_id, "expired")
                await record_audit(
                    s,
                    c.ctx,
                    action="media.upload_expired",
                    entity_type="media_asset",
                    entity_id=media_id,
                    changes={"status_from": "pending", "status_to": "expired"},
                    request_id=None,
                )
                log.info("media.upload_expired", media_id=str(media_id), job_id=str(c.job_id))
                key: str = row["storage_key"]
                return key
            if row["status"] in _CLEANUP and row["objects_removed_at"] is None:
                return str(row["storage_key"])
            return None  # uploaded, deleted or already cleaned: nothing to remove

        fence, key = await jobs.fenced(self.db, c, decide)
        if fence is Fence.NOT_CURRENT or key is None:
            return None
        try:
            await remove_upload_objects(self.storage, key)
        except StorageError as exc:
            raise _storage_error(exc) from None

        async def apply(s: AsyncSession) -> None:
            if await repo.mark_objects_removed(s, c.org_id, media_id):
                log.info("media.objects_removed", media_id=str(media_id), job_id=str(c.job_id))

        return apply


class RenditionHandler:
    def __init__(self, db: Database, storage: ObjectStorage, settings: Settings) -> None:
        self.db = db
        self.storage = storage
        self.options = Options.from_settings(settings)
        register_heif(settings.media_heic_enabled)

    async def run(self, c: Claim) -> Apply | None:
        media_id = _asset(c)
        async with tenant_session(self.db, c.ctx) as s:
            row = await repo.state(s, c.org_id, media_id)
            store_gps = await repo.store_gps_allowed(s, c.org_id)
        if row is None or row["status"] != "uploaded" or row["processing_status"] != "queued":
            return None
        if row["content_type"] not in RENDERABLE:
            return self._outcome(c, "not_applicable", None)
        try:
            data = await self.storage.get_bytes(row["storage_key"], row["byte_size"])
        except ObjectMissing:
            return self._outcome(c, "failed", "original_missing")
        except StorageError as exc:
            raise _storage_error(exc) from None
        if len(data) != row["byte_size"] or hashlib.sha256(data).digest() != bytes(row["sha256"]):
            return self._outcome(c, "failed", "original_integrity_mismatch")
        try:
            rendered = await anyio.to_thread.run_sync(render, data, self.options)
        except ProcessingFailed as failure:
            return self._outcome(c, "failed", failure.code)

        prefix = rendition_prefix(c.org_id, media_id, c.execution_id)
        preview_key, thumbnail_key = prefix + "preview.jpg", prefix + "thumbnail.jpg"
        try:
            await self.storage.put_bytes(preview_key, rendered.preview.data, "image/jpeg")
            await self.storage.put_bytes(thumbnail_key, rendered.thumbnail.data, "image/jpeg")
        except StorageError as exc:
            raise _storage_error(exc) from None
        gps = rendered.gps if store_gps else None
        values = {
            "width": rendered.width,
            "height": rendered.height,
            "captured_at": rendered.captured_at,
            "gps_lat": gps[0] if gps else None,
            "gps_lon": gps[1] if gps else None,
            "preview_key": preview_key,
            "preview_sha256": rendered.preview.sha256,
            "preview_width": rendered.preview.width,
            "preview_height": rendered.preview.height,
            "thumbnail_key": thumbnail_key,
            "thumbnail_sha256": rendered.thumbnail.sha256,
            "thumbnail_width": rendered.thumbnail.width,
            "thumbnail_height": rendered.thumbnail.height,
            "rendition_version": RENDITION_VERSION,
        }

        async def apply(s: AsyncSession) -> None:
            if await repo.record_rendition(s, c.org_id, media_id, values):
                await record_audit(
                    s,
                    c.ctx,
                    action="media.processed",
                    entity_type="media_asset",
                    entity_id=media_id,
                    changes={"processing_status": "succeeded", "execution_id": str(c.execution_id)},
                    request_id=None,
                )
                log.info(
                    "media.rendition_succeeded",
                    media_id=str(media_id),
                    execution_id=str(c.execution_id),
                    width=rendered.width,
                    height=rendered.height,
                )

        return apply

    def _outcome(self, c: Claim, status: str, code: str | None) -> Apply:
        media_id = _asset(c)
        if code is not None:
            log.warning("media.rendition_failed", media_id=str(media_id), error_code=code)

        async def apply(s: AsyncSession) -> None:
            if await repo.record_processing(s, c.org_id, media_id, status, code):
                await record_audit(
                    s,
                    c.ctx,
                    action="media.processed",
                    entity_type="media_asset",
                    entity_id=media_id,
                    changes={"processing_status": status, "error_code": code},
                    request_id=None,
                )

        return apply


class VideoFramesHandler:
    """Extract representative frames from uploaded videos via FFmpeg/FFprobe (UX-4)."""

    def __init__(self, db: Database, storage: ObjectStorage, settings: Settings) -> None:
        self.db = db
        self.storage = storage
        self.settings = settings
        self.options = Options.from_settings(settings)

    async def run(self, c: Claim) -> Apply | None:
        media_id = _asset(c)
        async with tenant_session(self.db, c.ctx) as s:
            row = await repo.state(s, c.org_id, media_id)
        if row is None or row["status"] != "uploaded" or row["processing_status"] != "queued":
            return None
        if row["kind"] != "video" or row["content_type"] not in VIDEO_TYPES:
            return self._outcome(c, "not_applicable", None)
        if row["inspection_id"] is None:
            return self._outcome(c, "failed", "video_missing_inspection")

        ext = "mov" if row["content_type"] == "video/quicktime" else "mp4"
        with tempfile.TemporaryDirectory(prefix="core-video-") as tmp:
            tmp_dir = Path(tmp)
            src_path = tmp_dir / f"source.{ext}"
            failed = await self._fetch_original(c, row, src_path)
            if failed is not None:
                return failed

            try:
                probe = await anyio.to_thread.run_sync(
                    lambda: probe_video(
                        src_path,
                        ffprobe_bin=self.settings.ffprobe_bin,
                        max_duration_s=self.settings.media_video_max_duration_s,
                    )
                )
                extracted = await anyio.to_thread.run_sync(
                    lambda: extract_frames(
                        src_path,
                        probe,
                        tmp_dir,
                        ffmpeg_bin=self.settings.ffmpeg_bin,
                        interval_s=self.settings.media_video_frame_interval_s,
                        max_frames=self.settings.media_video_max_frames,
                        options=self.options,
                    )
                )
            except VideoToolUnavailable as exc:
                raise RetryableJobError("video_tools_unavailable", str(exc)[:100] or None) from None
            except VideoProcessingError as failure:
                return self._outcome(c, "failed", failure.code)

        # Store parent video poster thumbnail (from frame 0) and child frame assets outside DB tx.
        first_thumb = extracted[0].rendered.thumbnail
        parent_thumb_key = rendition_prefix(c.org_id, media_id, c.execution_id) + "thumbnail.jpg"
        try:
            await self.storage.put_bytes(parent_thumb_key, first_thumb.data, "image/jpeg")
        except StorageError as exc:
            raise _storage_error(exc) from None

        frame_records = await self._store_frames(c, row, extracted)

        parent_values = {
            "width": probe.width,
            "height": probe.height,
            "duration_ms": probe.duration_ms,
            "thumbnail_key": parent_thumb_key,
            "thumbnail_sha256": first_thumb.sha256,
            "thumbnail_width": first_thumb.width,
            "thumbnail_height": first_thumb.height,
        }

        async def apply(s: AsyncSession) -> None:
            if await repo.record_video_frames(s, c.org_id, media_id, parent_values, frame_records):
                await record_audit(
                    s,
                    c.ctx,
                    action="media.video_frames_extracted",
                    entity_type="media_asset",
                    entity_id=media_id,
                    changes={
                        "processing_status": "succeeded",
                        "execution_id": str(c.execution_id),
                        "duration_ms": probe.duration_ms,
                        "frame_count": len(frame_records),
                    },
                    request_id=None,
                )
                log.info(
                    "media.video_frames_succeeded",
                    media_id=str(media_id),
                    duration_ms=probe.duration_ms,
                    frames=len(frame_records),
                )

        return apply

    async def _fetch_original(self, c: Claim, row: RowMapping, src_path: Path) -> Apply | None:
        """Download the original and check it; an outcome to apply if it is missing or altered."""
        try:
            size, digest = await self.storage.download_to_file(
                row["storage_key"], src_path, row["byte_size"]
            )
        except ObjectMissing:
            return self._outcome(c, "failed", "original_missing")
        except StorageError as exc:
            raise _storage_error(exc) from None
        if size != row["byte_size"] or digest != bytes(row["sha256"]):
            return self._outcome(c, "failed", "original_integrity_mismatch")
        return None

    async def _store_frames(
        self, c: Claim, row: RowMapping, extracted: Sequence[Any]
    ) -> list[dict[str, Any]]:
        """Write each extracted frame to storage (outside the DB transaction) and return its row."""
        stem = Path(row["original_filename"] or "video").stem[:180] or "video"
        records: list[dict[str, Any]] = []
        for frame in extracted:
            frame_id = uuid.uuid7()
            orig_key = original_key(c.org_id, frame_id, "jpg")
            prefix = rendition_prefix(c.org_id, frame_id, c.execution_id)
            preview_key = prefix + "preview.jpg"
            thumb_key = prefix + "thumbnail.jpg"
            preview = frame.rendered.preview
            thumb = frame.rendered.thumbnail
            try:
                await self.storage.put_bytes(orig_key, preview.data, "image/jpeg")
                await self.storage.put_bytes(preview_key, preview.data, "image/jpeg")
                await self.storage.put_bytes(thumb_key, thumb.data, "image/jpeg")
            except StorageError as exc:
                raise _storage_error(exc) from None
            mins, secs = divmod(frame.timestamp_ms // 1000, 60)
            frame_name = f"{stem}_f{frame.frame_index + 1:02d}_{mins:02d}m{secs:02d}s.jpg"[:255]
            records.append(
                {
                    "id": frame_id,
                    "inspection_id": row["inspection_id"],
                    "storage_key": orig_key,
                    "original_filename": frame_name,
                    "byte_size": len(preview.data),
                    "sha256": preview.sha256,
                    "width": frame.rendered.width,
                    "height": frame.rendered.height,
                    "rendition_key": preview_key,
                    "rendition_sha256": preview.sha256,
                    "rendition_width": preview.width,
                    "rendition_height": preview.height,
                    "rendition_version": RENDITION_VERSION,
                    "thumbnail_key": thumb_key,
                    "thumbnail_sha256": thumb.sha256,
                    "thumbnail_width": thumb.width,
                    "thumbnail_height": thumb.height,
                    "frame_index": frame.frame_index,
                    "frame_timestamp_ms": frame.timestamp_ms,
                    "uploaded_by": row["uploaded_by"],
                }
            )
        return records

    def _outcome(self, c: Claim, status: str, code: str | None) -> Apply:
        media_id = _asset(c)
        if code is not None:
            log.warning("media.video_frames_failed", media_id=str(media_id), error_code=code)

        async def apply(s: AsyncSession) -> None:
            if await repo.record_processing(s, c.org_id, media_id, status, code):
                await record_audit(
                    s,
                    c.ctx,
                    action="media.processed",
                    entity_type="media_asset",
                    entity_id=media_id,
                    changes={"processing_status": status, "error_code": code},
                    request_id=None,
                )

        return apply
