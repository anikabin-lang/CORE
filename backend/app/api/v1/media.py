"""Media: /api/v1/orgs/{org_id}/media… (API_CONTRACTS.md §3.1, D-026).

Uploads go straight from the client to object storage through short-lived
signed URLs; file bytes never pass through the API.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from app.api.deps import Db, RequestId, get_settings, require
from app.core.config import Settings
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.storage import ObjectStorage
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.media.schemas import MediaComplete, MediaOut, UploadIntentCreate, UploadIntentOut
from app.modules.media.service import MediaService

router = APIRouter(prefix="/orgs/{org_id}", tags=["media"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanUpload = Annotated[TenantContext, Depends(require(Permission.INSPECTION_WRITE))]


def media_service(
    request: Request, db: Db, settings: Annotated[Settings, Depends(get_settings)]
) -> MediaService:
    storage: ObjectStorage | None = getattr(request.app.state, "storage", None)
    return MediaService(db, settings, storage)


Media = Annotated[MediaService, Depends(media_service)]


@router.post(
    "/media/upload-intents",
    status_code=status.HTTP_201_CREATED,
    summary="Create pending media and get signed upload URLs (Idempotency-Key required)",
)
async def create_upload_intents(
    request: Request,
    body: UploadIntentCreate,
    ctx: CanUpload,
    svc: Media,
    rid: RequestId,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> UploadIntentOut:
    return await svc.create_intents(
        ctx, body, idempotency_key=idempotency_key, path=request.url.path, rid=rid
    )


@router.post("/media/{media_id}/complete", summary="Verify the stored file and accept it")
async def complete_upload(
    media_id: uuid.UUID, body: MediaComplete, ctx: CanUpload, svc: Media, rid: RequestId
) -> MediaOut:
    return await svc.complete(ctx, media_id, body, rid)


@router.post("/media/{media_id}/abort", summary="Cancel a pending upload")
async def abort_upload(media_id: uuid.UUID, ctx: CanUpload, svc: Media, rid: RequestId) -> MediaOut:
    return await svc.abort(ctx, media_id, rid)


@router.get("/media", summary="List media of one inspection or one load")
async def list_media(
    ctx: CanRead,
    svc: Media,
    inspection_id: uuid.UUID | None = None,
    load_id: uuid.UUID | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[MediaOut]:
    return await svc.list_media(
        ctx,
        inspection_id=inspection_id,
        load_id=load_id,
        cursor=decode_cursor(cursor),
        limit=limit,
    )


@router.get("/media/{media_id}", summary="Get media metadata and short-lived download URLs")
async def get_media(media_id: uuid.UUID, ctx: CanRead, svc: Media) -> MediaOut:
    return await svc.get_media(ctx, media_id)
