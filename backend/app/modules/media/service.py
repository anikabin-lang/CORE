"""Media upload lifecycle (FILE_STORAGE_AND_MEDIA.md §3, DATA_FLOW.md §4.5, D-026).

``pending`` -> ``uploaded`` (verified) | ``rejected`` (stored bytes do not match
the intent) | ``expired`` (window closed) | ``cancelled`` (client aborted).

* **Intent** (one transaction): check the owner under a row lock, insert the
  pending assets, queue one ``media_pending_expiry`` job per asset for the end
  of its upload window, audit, and store the ``Idempotency-Key`` response
  (only the asset ids). Then, with no transaction open: create multipart
  uploads where needed and sign fresh URLs. A replay with the same key signs
  fresh URLs for the same assets, so it never creates a second asset or job.
* **Complete**: with no transaction open, finish a multipart upload (the
  server lists the parts) and stream the stored object once (size, SHA-256,
  first bytes). Then one short transaction locks the row and accepts the
  result only if the asset is still ``pending``. Expiry takes the same lock
  and commits ``expired`` before deleting anything, so whichever commits
  first wins and a completion is never accepted after expiry.
* **Abort**: ``pending`` -> ``cancelled``, then a best-effort clean-up; the
  expiry job is the clean-up that is guaranteed to run.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import idempotency
from app.core.audit import record_audit
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError, Conflict, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.pagination import Page, page
from app.core.storage import (
    ObjectExists,
    ObjectMissing,
    ObjectStorage,
    StorageError,
    StoredObject,
    UploadMissing,
)
from app.core.tenancy import TenantContext, tenant_session
from app.modules import lifecycle
from app.modules.identity.permissions import Permission, authorize
from app.modules.inspections import repository as inspections_repo
from app.modules.jobs import service as jobs
from app.modules.jobs.kinds import JobKind
from app.modules.loads import repository as loads_repo
from app.modules.media import repository as repo
from app.modules.media.policy import RENDERABLE, VIDEO_TYPES, MediaPolicy, original_key
from app.modules.media.schemas import (
    MediaComplete,
    MediaOut,
    UploadInstructions,
    UploadIntentCreate,
    UploadIntentOut,
    UploadPart,
)
from app.modules.media.sniff import sniff

log = get_logger("app.media")


class StorageNotConfigured(AppError):
    status = 503
    code = "storage_not_configured"
    title = "Service Unavailable"


class StorageUnavailable(AppError):
    status = 503
    code = "storage_unavailable"
    title = "Service Unavailable"


class UploadIncomplete(Conflict):
    code = "upload_incomplete"


class UploadMissingError(Conflict):
    code = "upload_missing"


class UploadClosed(Conflict):
    """The asset is no longer pending (expired, cancelled, deleted)."""

    code = "upload_closed"


class ChecksumConflict(Conflict):
    code = "checksum_conflict"


class UploadRejected(ValidationFailed):
    code = "upload_rejected"


@dataclass(frozen=True, slots=True)
class _Verdict:
    sha256: bytes
    rejection: str | None  # None: the stored object matches the intent


def _invalid(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(errors=[{"field": field, "message": message}])


def _rejection_reason(row: RowMapping, measured: StoredObject, claimed: bytes) -> str | None:
    """Why the stored object does not match the upload intent (None: it matches)."""
    if measured.size != row["byte_size"]:
        return "size_mismatch"
    if measured.content_type != row["content_type"]:
        return "content_type_mismatch"
    if sniff(measured.head) != row["content_type"]:
        return "content_mismatch"
    if measured.sha256 != claimed:
        return "checksum_mismatch"
    return None


def _closed(status: str, rejection_code: str | None) -> AppError:
    if status == "rejected":
        return UploadRejected(
            "The stored file did not match the upload intent.",
            errors=[{"field": "file", "message": rejection_code or "rejected"}],
        )
    return UploadClosed(f"This upload is {status}.")


class MediaService:
    def __init__(self, db: Database, settings: Settings, storage: ObjectStorage | None) -> None:
        self.db = db
        self.settings = settings
        self.policy = MediaPolicy.from_settings(settings)
        self._storage = storage
        # Test seam: runs between verification and the locked transaction.
        self.after_verify: Callable[[], Awaitable[None]] | None = None

    @property
    def storage(self) -> ObjectStorage:
        if self._storage is None:
            raise StorageNotConfigured("Object storage is not configured.")
        return self._storage

    # ------------------------------------------------------------------ intents

    async def create_intents(
        self,
        ctx: TenantContext,
        body: UploadIntentCreate,
        *,
        idempotency_key: str | None,
        path: str,
        rid: str | None = None,
    ) -> UploadIntentOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        key = idempotency.validate_key(idempotency_key)
        storage = self.storage
        files = self._validate_files(body)
        digest = idempotency.request_hash("POST", path, body.model_dump(mode="json"))
        async with tenant_session(self.db, ctx) as s:
            stored = await idempotency.begin(s, ctx, key, digest)
            if stored is not None:
                ids = [uuid.UUID(i) for i in stored["media_asset_ids"]]
                log.info("media.upload_intent_replayed", count=len(ids))
            else:
                ids = await self._create_assets(s, ctx, body, files, rid)
                await idempotency.finish(
                    s, ctx, key, 201, {"media_asset_ids": [str(i) for i in ids]}
                )
        return UploadIntentOut(items=await self._instructions(ctx, ids, storage))

    def _validate_files(self, body: UploadIntentCreate) -> list[tuple[str, str]]:
        """(kind, extension) per file, or 422 naming the first bad field."""
        if len(body.files) > self.policy.max_files:
            raise _invalid("files", f"at most {self.policy.max_files} files per request")
        checked: list[tuple[str, str]] = []
        for i, f in enumerate(body.files):
            kind = f.kind or self.policy.default_kind(
                f.content_type, for_load=body.load_id is not None
            )
            if kind is None:
                raise _invalid(f"files[{i}].content_type", "not an accepted media type")
            if body.load_id is not None and kind != "document":
                raise _invalid(f"files[{i}].kind", "only documents attach directly to a load")
            extension = self.policy.types[kind].get(f.content_type)
            if extension is None:
                raise _invalid(f"files[{i}].content_type", f"not accepted for {kind}")
            limit = self.policy.max_bytes[kind]
            if f.byte_size > limit:
                raise _invalid(f"files[{i}].byte_size", f"at most {limit} bytes for {kind}")
            checked.append((kind, extension))
        return checked

    async def _create_assets(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        body: UploadIntentCreate,
        files: list[tuple[str, str]],
        rid: str | None,
    ) -> list[uuid.UUID]:
        if body.inspection_id is not None:
            inspection = await inspections_repo.lock_open_inspection(
                s, ctx.org_id, body.inspection_id
            )
            if inspection is None:
                raise NotFound("Inspection not found.")
            if inspection["status"] not in lifecycle.INSPECTION_ACCEPTS_MEDIA:
                raise Conflict(f"A {inspection['status']} inspection accepts no new media.")
        else:
            assert body.load_id is not None
            if await loads_repo.get_load(s, ctx.org_id, body.load_id, lock=True) is None:
                raise NotFound("Load not found.")
        ids: list[uuid.UUID] = []
        for f, (kind, extension) in zip(body.files, files, strict=True):
            media_id = uuid.uuid7()
            row = await repo.insert(
                s,
                ctx.org_id,
                {
                    "id": media_id,
                    "inspection_id": body.inspection_id,
                    "load_id": body.load_id,
                    "kind": kind,
                    "storage_key": original_key(ctx.org_id, media_id, extension),
                    "original_filename": f.filename,
                    "content_type": f.content_type,
                    "byte_size": f.byte_size,
                    "captured_at": f.captured_at,
                    "uploaded_by": ctx.user_id,
                    "window_s": self.policy.upload_window_s,
                },
            )
            # Expiry is due when the window closes; committed with the asset.
            await jobs.enqueue(
                s,
                ctx.org_id,
                JobKind.MEDIA_PENDING_EXPIRY,
                media_asset_id=media_id,
                max_attempts=self.settings.job_max_attempts,
                available_at=row["upload_expires_at"],
            )
            multipart = self.policy.multipart(f.byte_size)
            # The file name can hold personal details; it stays out of audit and logs.
            await record_audit(
                s,
                ctx,
                action="media.upload_intent_created",
                entity_type="media_asset",
                entity_id=media_id,
                changes={
                    "inspection_id": body.inspection_id,
                    "load_id": body.load_id,
                    "kind": kind,
                    "content_type": f.content_type,
                    "byte_size": f.byte_size,
                    "multipart": multipart,
                },
                request_id=rid,
            )
            log.info(
                "media.upload_intent_created",
                media_id=str(media_id),
                kind=kind,
                content_type=f.content_type,
                byte_size=f.byte_size,
                multipart=multipart,
            )
            ids.append(media_id)
        return ids

    async def _instructions(
        self, ctx: TenantContext, ids: list[uuid.UUID], storage: ObjectStorage
    ) -> list[UploadInstructions]:
        async with tenant_session(self.db, ctx) as s:
            rows = {r["id"]: r for r in await repo.states(s, ctx.org_id, ids)}
        items: list[UploadInstructions] = []
        for media_id in ids:  # request order
            row = rows[media_id]
            items.append(await self._instruction(ctx, row, storage))
        return items

    async def _instruction(
        self, ctx: TenantContext, row: RowMapping, storage: ObjectStorage
    ) -> UploadInstructions:
        closed = UploadInstructions(
            media_asset_id=row["id"],
            status=row["status"],
            method=None,
            upload_expires_at=row["upload_expires_at"],
        )
        if row["status"] != "pending":
            return closed
        remaining = (row["upload_expires_at"] - row["db_now"]).total_seconds()
        ttl = int(min(self.policy.upload_url_ttl_s, remaining))
        if ttl < 1:
            return closed  # the window has closed; expiry will follow
        expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
        key: str = row["storage_key"]
        if not self.policy.multipart(row["byte_size"]):
            return UploadInstructions(
                media_asset_id=row["id"],
                status="pending",
                method="PUT",
                upload_url=storage.presign_put(key, row["content_type"], row["byte_size"], ttl),
                headers={"Content-Type": row["content_type"], "If-None-Match": "*"},
                expires_at=expires_at,
                upload_expires_at=row["upload_expires_at"],
            )
        upload_id, part_size = await self._multipart_upload(ctx, row, storage)
        sizes = self.policy.part_sizes(row["byte_size"], part_size)
        parts = [
            UploadPart(
                part_number=n,
                byte_size=size,
                upload_url=storage.presign_part(key, upload_id, n, size, ttl),
            )
            for n, size in enumerate(sizes, start=1)
        ]
        return UploadInstructions(
            media_asset_id=row["id"],
            status="pending",
            method="multipart",
            part_size=part_size,
            parts=parts,
            expires_at=expires_at,
            upload_expires_at=row["upload_expires_at"],
        )

    async def _multipart_upload(
        self, ctx: TenantContext, row: RowMapping, storage: ObjectStorage
    ) -> tuple[str, int]:
        """The asset's multipart upload, created on first use (outside any
        transaction). Of two concurrent creators, the first to record its id
        wins and the other aborts its own upload."""
        if row["multipart_upload_id"] is not None:
            return row["multipart_upload_id"], row["multipart_part_size"]
        part_size = self.policy.part_size
        try:
            created = await storage.create_multipart(row["storage_key"], row["content_type"])
        except StorageError as exc:
            raise StorageUnavailable("Object storage is unavailable.") from exc
        async with tenant_session(self.db, ctx) as s:
            current = await repo.set_multipart(s, ctx.org_id, row["id"], created, part_size)
            fresh = await repo.state(s, ctx.org_id, row["id"])
        if current != created:
            await storage.abort_multipart(row["storage_key"], created)
        if current is None or fresh is None:
            raise UploadClosed("This upload is no longer pending.")
        return current, fresh["multipart_part_size"]

    # ---------------------------------------------------------------- complete

    async def complete(
        self, ctx: TenantContext, media_id: uuid.UUID, body: MediaComplete, rid: str | None = None
    ) -> MediaOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        storage = self.storage
        claimed = bytes.fromhex(body.sha256)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.state(s, ctx.org_id, media_id)
        if row is None:
            raise NotFound("Media not found.")
        if row["status"] != "pending":
            return await self._settled(ctx, row, claimed)

        verdict = await self._verify(row, claimed, storage)
        if self.after_verify is not None:
            await self.after_verify()

        async with tenant_session(self.db, ctx) as s:
            locked = await repo.state(s, ctx.org_id, media_id, lock=True)
            assert locked is not None
            if locked["status"] != "pending":
                settled = locked
            else:
                settled = None
                await self._record(s, ctx, locked, verdict, rid)
        if settled is not None:
            return await self._settled(ctx, settled, claimed)
        if verdict.rejection is not None:
            raise _closed("rejected", verdict.rejection)
        return await self.get_media(ctx, media_id)

    async def _settled(self, ctx: TenantContext, row: RowMapping, claimed: bytes) -> MediaOut:
        """A repeated (or raced) completion of an asset that is no longer pending."""
        if row["status"] == "uploaded":
            if bytes(row["sha256"]) != claimed:
                raise ChecksumConflict("The upload was completed with a different SHA-256.")
            return await self.get_media(ctx, row["id"])
        if row["status"] == "deleted":
            raise NotFound("Media not found.")
        async with tenant_session(self.db, ctx) as s:
            full = await repo.get(s, ctx.org_id, row["id"])
        raise _closed(row["status"], full["rejection_code"] if full else None)

    async def _verify(self, row: RowMapping, claimed: bytes, storage: ObjectStorage) -> _Verdict:
        key: str = row["storage_key"]
        try:
            if row["multipart_upload_id"] is not None:
                await self._finish_multipart(row, storage)
            elif self.policy.multipart(row["byte_size"]):
                raise UploadIncomplete("No part of this upload has been received.")
            measured = await storage.measure(key, row["byte_size"])
        except ObjectMissing as exc:
            log.warning("media.verification_failed", media_id=str(row["id"]), reason="missing")
            raise UploadMissingError("The file has not been uploaded.") from exc
        except UploadIncomplete:
            log.warning("media.verification_failed", media_id=str(row["id"]), reason="incomplete")
            raise
        except StorageError as exc:
            log.warning("media.storage_error", media_id=str(row["id"]), error=str(exc))
            raise StorageUnavailable("Object storage is unavailable.") from exc
        rejection = _rejection_reason(row, measured, claimed)
        if rejection is not None:
            log.warning("media.verification_failed", media_id=str(row["id"]), reason=rejection)
        return _Verdict(measured.sha256, rejection)

    async def _finish_multipart(self, row: RowMapping, storage: ObjectStorage) -> None:
        key, upload_id = row["storage_key"], row["multipart_upload_id"]
        planned = self.policy.part_sizes(row["byte_size"], row["multipart_part_size"])
        try:
            parts = await storage.list_parts(key, upload_id)
        except UploadMissing:
            return  # completed (or aborted) already: the object decides
        received = {p.number: p.size for p in parts}
        expected = dict(enumerate(planned, start=1))
        if received != expected:
            complete = sum(1 for n, size in expected.items() if received.get(n) == size)
            raise UploadIncomplete(f"{complete} of {len(planned)} parts have been received.")
        # A concurrent completion may have won: the stored object decides.
        with contextlib.suppress(ObjectExists, UploadMissing):
            await storage.complete_multipart(key, upload_id, sorted(parts, key=lambda p: p.number))

    async def _record(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        row: RowMapping,
        verdict: _Verdict,
        rid: str | None,
    ) -> None:
        media_id = row["id"]
        if verdict.rejection is not None:
            await repo.set_status(s, ctx.org_id, media_id, "rejected", verdict.rejection)
            await record_audit(
                s,
                ctx,
                action="media.upload_rejected",
                entity_type="media_asset",
                entity_id=media_id,
                changes={
                    "status_from": "pending",
                    "status_to": "rejected",
                    "reason": verdict.rejection,
                },
                request_id=rid,
            )
            return
        renderable = row["content_type"] in RENDERABLE
        video_processable = row["kind"] == "video" and row["content_type"] in VIDEO_TYPES
        processing = "queued" if (renderable or video_processable) else "not_applicable"
        await repo.mark_uploaded(s, ctx.org_id, media_id, verdict.sha256, processing)
        if renderable:
            await jobs.enqueue(
                s,
                ctx.org_id,
                JobKind.MEDIA_RENDITION,
                media_asset_id=media_id,
                max_attempts=self.settings.job_max_attempts,
            )
        elif video_processable:
            await jobs.enqueue(
                s,
                ctx.org_id,
                JobKind.VIDEO_FRAMES,
                media_asset_id=media_id,
                max_attempts=self.settings.job_max_attempts,
            )
        await record_audit(
            s,
            ctx,
            action="media.upload_completed",
            entity_type="media_asset",
            entity_id=media_id,
            changes={
                "status_from": "pending",
                "status_to": "uploaded",
                "sha256": verdict.sha256.hex(),
                "processing_status": processing,
            },
            request_id=rid,
        )
        log.info("media.upload_completed", media_id=str(media_id), processing=processing)

    # ------------------------------------------------------------------- abort

    async def abort(
        self, ctx: TenantContext, media_id: uuid.UUID, rid: str | None = None
    ) -> MediaOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        storage = self.storage
        async with tenant_session(self.db, ctx) as s:
            row = await repo.state(s, ctx.org_id, media_id, lock=True)
            if row is None or row["status"] == "deleted":
                raise NotFound("Media not found.")
            if row["status"] not in ("pending", "cancelled"):
                raise UploadClosed(f"This upload is {row['status']} and cannot be cancelled.")
            if row["status"] == "pending":
                await repo.set_status(s, ctx.org_id, media_id, "cancelled")
                await record_audit(
                    s,
                    ctx,
                    action="media.upload_cancelled",
                    entity_type="media_asset",
                    entity_id=media_id,
                    changes={"status_from": "pending", "status_to": "cancelled"},
                    request_id=rid,
                )
        # Best effort now; the expiry job repeats it and records the removal.
        try:
            await remove_upload_objects(storage, row["storage_key"])
        except StorageError as exc:
            log.warning("media.cleanup_deferred", media_id=str(media_id), error=str(exc))
        return await self.get_media(ctx, media_id)

    # ------------------------------------------------------------------- reads

    async def get_media(self, ctx: TenantContext, media_id: uuid.UUID) -> MediaOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get(s, ctx.org_id, media_id)
        if row is None:
            raise NotFound("Media not found.")
        return self._out(row)

    async def list_media(
        self,
        ctx: TenantContext,
        *,
        inspection_id: uuid.UUID | None,
        load_id: uuid.UUID | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[MediaOut]:
        authorize(ctx, Permission.ORG_READ)
        if (inspection_id is None) == (load_id is None):
            raise _invalid("inspection_id", "give exactly one of inspection_id and load_id")
        async with tenant_session(self.db, ctx) as s:
            rows = await repo.list_for_owner(
                s,
                ctx.org_id,
                inspection_id=inspection_id,
                load_id=load_id,
                cursor=cursor,
                limit=limit,
            )
        return page(rows, limit, self._out, _id)

    def _out(self, row: RowMapping) -> MediaOut:
        values: dict[str, Any] = dict(row)
        sha = values.pop("sha256")
        values["sha256"] = None if sha is None else bytes(sha).hex()
        keys = {k: values.pop(k) for k in ("storage_key", "preview_key", "thumbnail_key")}
        if row["status"] == "uploaded" and self._storage is not None:
            ttl = self.policy.download_url_ttl_s
            sign = self._storage.presign_get
            values["download_url"] = sign(keys["storage_key"], ttl)
            if keys["preview_key"]:
                values["preview_url"] = sign(keys["preview_key"], ttl)
            if keys["thumbnail_key"]:
                values["thumbnail_url"] = sign(keys["thumbnail_key"], ttl)
        return MediaOut.model_validate(values)


def _id(row: RowMapping) -> uuid.UUID:
    value: uuid.UUID = row["id"]
    return value


async def remove_upload_objects(storage: ObjectStorage, key: str) -> None:
    """Abort every unfinished multipart upload for ``key`` and delete the object.
    Idempotent: nothing there is not an error."""
    for upload_id in await storage.multipart_uploads_for(key):
        await storage.abort_multipart(key, upload_id)
    await storage.delete(key)
