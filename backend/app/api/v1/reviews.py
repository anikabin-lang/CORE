"""Human reviews: /api/v1/orgs/{org_id}/predictions/{id}/reviews and
/media/{id}/reviews (API_CONTRACTS.md §3.5, D-027). Append-only."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import Db, RequestId, require
from app.core.config import Settings
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.reviews.schemas import AddedDetectionCreate, PredictionReviewCreate, ReviewOut
from app.modules.reviews.service import ReviewService

router = APIRouter(prefix="/orgs/{org_id}", tags=["reviews"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanReview = Annotated[TenantContext, Depends(require(Permission.REVIEW_SUBMIT))]


def review_service(request: Request, db: Db) -> ReviewService:
    settings: Settings = request.app.state.settings
    return ReviewService(db, settings.inference_adapter)


Reviews = Annotated[ReviewService, Depends(review_service)]


@router.post(
    "/predictions/{prediction_id}/reviews",
    status_code=status.HTTP_201_CREATED,
    summary="Accept, correct, mark uncertain or reject a prediction",
)
async def review_prediction(
    prediction_id: uuid.UUID,
    body: PredictionReviewCreate,
    ctx: CanReview,
    svc: Reviews,
    rid: RequestId,
) -> ReviewOut:
    return await svc.review_prediction(ctx, prediction_id, body, rid)


@router.get("/predictions/{prediction_id}/reviews", summary="A prediction's review history")
async def list_prediction_reviews(
    prediction_id: uuid.UUID,
    ctx: CanRead,
    svc: Reviews,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[ReviewOut]:
    return await svc.list_for_prediction(
        ctx, prediction_id, cursor=decode_cursor(cursor), limit=limit
    )


@router.post(
    "/media/{media_id}/reviews",
    status_code=status.HTTP_201_CREATED,
    summary="Add a detection the model missed",
)
async def add_missed_detection(
    media_id: uuid.UUID, body: AddedDetectionCreate, ctx: CanReview, svc: Reviews, rid: RequestId
) -> ReviewOut:
    return await svc.add_detection(ctx, media_id, body, rid)


@router.get("/media/{media_id}/reviews", summary="Every review about one media asset")
async def list_media_reviews(
    media_id: uuid.UUID,
    ctx: CanRead,
    svc: Reviews,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[ReviewOut]:
    return await svc.list_for_media(ctx, media_id, cursor=decode_cursor(cursor), limit=limit)
