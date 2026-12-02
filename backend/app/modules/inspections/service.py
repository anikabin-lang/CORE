"""Business rules for inspections and media metadata.

Inspections (D-015): one subject, a survey or a load, fixed at creation.
Creating one locks the subject, checks that it accepts inspections, and
starts it: a ``draft`` survey becomes ``in_progress``; a ``received`` or
``reviewed`` load becomes ``inspecting``. Both are audited.

Media (D-024): exactly one owner. Photos and videos belong to an inspection;
loose load documents (challans, delivery notes) may belong to the load
directly. Only an ``open`` inspection accepts media: the service checks
under a row lock and a database trigger enforces the same rule. Task 05
registers metadata only; uploads, URLs and renditions are Task 07.

The side effects on surveys and loads write those tables in the same
transaction, so this module uses the places and loads repositories directly.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.db import Database
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, page
from app.core.tenancy import TenantContext, tenant_session
from app.modules import lifecycle
from app.modules.identity.permissions import Permission, authorize
from app.modules.inspections import repository as repo
from app.modules.inspections.schemas import (
    InspectionCreate,
    InspectionOut,
    InspectionStatusUpdate,
    MediaKind,
    MediaOut,
)
from app.modules.loads import repository as loads_repo
from app.modules.places import repository as places_repo

MB = 1024 * 1024

# FILE_STORAGE_AND_MEDIA.md §4. Documents may be PDFs or photographed paper
# (DATABASE.md §4.3: challan photos are documents).
_IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/heic": "heic", "image/webp": "webp"}
ACCEPTED_MEDIA: dict[MediaKind, tuple[dict[str, str], int]] = {
    "image": (_IMAGE_TYPES, 25 * MB),
    "video": ({"video/mp4": "mp4", "video/quicktime": "mov"}, 500 * MB),
    "document": ({"application/pdf": "pdf", **_IMAGE_TYPES}, 25 * MB),
}


@dataclass(frozen=True)
class MediaRegistration:
    kind: MediaKind
    content_type: str
    byte_size: int
    original_filename: str | None = None
    captured_at: datetime | None = None


def _inspection(row: RowMapping) -> InspectionOut:
    return InspectionOut.model_validate(dict(row))


def _media(row: RowMapping) -> MediaOut:
    return MediaOut.model_validate(dict(row))


def _id(row: RowMapping) -> uuid.UUID:
    value: uuid.UUID = row["id"]
    return value


def _invalid(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(message, errors=[{"field": field, "message": message}])


class InspectionsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------ inspections

    async def create_for_survey(
        self, ctx: TenantContext, survey_id: uuid.UUID, body: InspectionCreate, rid: str | None
    ) -> InspectionOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        async with tenant_session(self.db, ctx) as s:
            survey = await places_repo.get_survey(s, ctx.org_id, survey_id, lock=True)
            if survey is None:
                raise NotFound("Survey not found.")
            if survey["status"] not in lifecycle.SURVEY_ACCEPTS_INSPECTIONS:
                raise Conflict(f"A {survey['status']} survey accepts no new inspections.")
            row = await self._insert(s, ctx, "pre_demolition", survey_id, None, body, rid)
            if survey["status"] == "draft":
                await places_repo.set_survey_status(s, ctx.org_id, survey_id, "in_progress")
                await _status_audit(
                    s,
                    ctx,
                    "survey",
                    "pre_demolition_survey",
                    survey_id,
                    "draft",
                    "in_progress",
                    rid,
                )
        return _inspection(row)

    async def create_for_load(
        self, ctx: TenantContext, load_id: uuid.UUID, body: InspectionCreate, rid: str | None
    ) -> InspectionOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        async with tenant_session(self.db, ctx) as s:
            load = await loads_repo.get_load(s, ctx.org_id, load_id, lock=True)
            if load is None:
                raise NotFound("Load not found.")
            if load["status"] not in lifecycle.LOAD_ACCEPTS_INSPECTIONS:
                raise Conflict(f"A load that is {load['status']} accepts no new inspections.")
            row = await self._insert(s, ctx, "incoming_load", None, load_id, body, rid)
            if load["status"] != "inspecting":
                await loads_repo.set_load_status(s, ctx.org_id, load_id, "inspecting")
                await _status_audit(
                    s, ctx, "load", "incoming_load", load_id, load["status"], "inspecting", rid
                )
        return _inspection(row)

    async def _insert(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        context: str,
        survey_id: uuid.UUID | None,
        load_id: uuid.UUID | None,
        body: InspectionCreate,
        rid: str | None,
    ) -> RowMapping:
        row = await repo.insert_inspection(
            s,
            ctx.org_id,
            {
                "id": uuid.uuid7(),
                "context": context,
                "survey_id": survey_id,
                "load_id": load_id,
                "created_by": ctx.user_id,
                **body.model_dump(),
            },
        )
        await record_audit(
            s,
            ctx,
            action="inspection.created",
            entity_type="inspection",
            entity_id=row["id"],
            changes={"context": context, "survey_id": survey_id, "load_id": load_id},
            request_id=rid,
        )
        return row

    async def get_inspection(self, ctx: TenantContext, inspection_id: uuid.UUID) -> InspectionOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_inspection(s, ctx.org_id, inspection_id)
        if row is None:
            raise NotFound("Inspection not found.")
        return _inspection(row)

    async def list_inspections(
        self,
        ctx: TenantContext,
        *,
        survey_id: uuid.UUID | None,
        load_id: uuid.UUID | None,
        status: str | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[InspectionOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            rows = await repo.list_inspections(
                s,
                ctx.org_id,
                survey_id=survey_id,
                load_id=load_id,
                status=status,
                cursor=cursor,
                limit=limit,
            )
        return page(rows, limit, _inspection, _id)

    async def change_status(
        self,
        ctx: TenantContext,
        inspection_id: uuid.UUID,
        body: InspectionStatusUpdate,
        rid: str | None,
    ) -> InspectionOut:
        """``open -> completed`` or ``open -> void`` (with a reason). Both are final."""
        authorize(ctx, Permission.INSPECTION_WRITE)
        if body.status == "void" and body.void_reason is None:
            raise _invalid("void_reason", "a reason is required to void an inspection")
        if body.status != "void" and body.void_reason is not None:
            raise _invalid("void_reason", "only a void inspection has a reason")
        async with tenant_session(self.db, ctx) as s:
            current = await repo.get_inspection(s, ctx.org_id, inspection_id, lock=True)
            if current is None:
                raise NotFound("Inspection not found.")
            lifecycle.check_move(lifecycle.INSPECTION, "inspection", current["status"], body.status)
            row = await repo.close_inspection(
                s, ctx.org_id, inspection_id, body.status, body.void_reason
            )
            await _status_audit(
                s,
                ctx,
                "inspection",
                "inspection",
                inspection_id,
                current["status"],
                body.status,
                rid,
            )
        return _inspection(row)

    # ------------------------------------------------------------------ media

    async def register_media(
        self,
        ctx: TenantContext,
        media: MediaRegistration,
        *,
        inspection_id: uuid.UUID | None = None,
        load_id: uuid.UUID | None = None,
        rid: str | None = None,
    ) -> MediaOut:
        """Attach media metadata (status ``pending``) to its single owner.

        Used by the upload flow in Task 07; there is no public endpoint yet.
        """
        authorize(ctx, Permission.INSPECTION_WRITE)
        if (inspection_id is None) == (load_id is None):
            raise _invalid("owner", "media belongs to exactly one inspection or load")
        if load_id is not None and media.kind != "document":
            raise _invalid("kind", "only documents attach directly to a load")
        types, max_size = ACCEPTED_MEDIA[media.kind]
        extension = types.get(media.content_type)
        if extension is None:
            raise _invalid("content_type", f"not accepted for {media.kind}")
        if not 0 < media.byte_size <= max_size:
            raise _invalid("byte_size", f"must be between 1 and {max_size} bytes")
        media_id = uuid.uuid7()
        async with tenant_session(self.db, ctx) as s:
            if inspection_id is not None:
                inspection = await repo.lock_open_inspection(s, ctx.org_id, inspection_id)
                if inspection is None:
                    raise NotFound("Inspection not found.")
                if inspection["status"] not in lifecycle.INSPECTION_ACCEPTS_MEDIA:
                    raise Conflict(f"A {inspection['status']} inspection accepts no new media.")
            else:
                assert load_id is not None
                load = await loads_repo.get_load(s, ctx.org_id, load_id, lock=True)
                if load is None:
                    raise NotFound("Load not found.")
            row = await repo.insert_media(
                s,
                ctx.org_id,
                {
                    "id": media_id,
                    "inspection_id": inspection_id,
                    "load_id": load_id,
                    "kind": media.kind,
                    "storage_key": f"orgs/{ctx.org_id}/media/{media_id}/original.{extension}",
                    "original_filename": media.original_filename,
                    "content_type": media.content_type,
                    "byte_size": media.byte_size,
                    "captured_at": media.captured_at,
                    "uploaded_by": ctx.user_id,
                },
            )
            # The file name can hold personal details; it stays out of the audit record.
            await record_audit(
                s,
                ctx,
                action="media.registered",
                entity_type="media_asset",
                entity_id=media_id,
                changes={
                    "inspection_id": inspection_id,
                    "load_id": load_id,
                    "kind": media.kind,
                    "content_type": media.content_type,
                    "byte_size": media.byte_size,
                },
                request_id=rid,
            )
        return _media(row)

    async def get_media(self, ctx: TenantContext, media_id: uuid.UUID) -> MediaOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_media(s, ctx.org_id, media_id)
        if row is None:
            raise NotFound("Media not found.")
        return _media(row)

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
            rows = await repo.list_media(
                s,
                ctx.org_id,
                inspection_id=inspection_id,
                load_id=load_id,
                cursor=cursor,
                limit=limit,
            )
        return page(rows, limit, _media, _id)


async def _status_audit(
    s: AsyncSession,
    ctx: TenantContext,
    what: str,
    entity_type: str,
    entity_id: uuid.UUID,
    old: str,
    new: str,
    rid: str | None,
) -> None:
    await record_audit(
        s,
        ctx,
        action=f"{what}.status_changed",
        entity_type=entity_type,
        entity_id=entity_id,
        changes={"status_from": old, "status_to": new},
        request_id=rid,
    )
