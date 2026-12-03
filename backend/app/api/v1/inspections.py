"""Inspections: /api/v1/orgs/{org_id}/… (media: app.api.v1.media)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import Db, RequestId, require
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.inspections.schemas import (
    InspectionCreate,
    InspectionOut,
    InspectionStatus,
    InspectionStatusUpdate,
)
from app.modules.inspections.service import InspectionsService

router = APIRouter(prefix="/orgs/{org_id}", tags=["inspections"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanInspect = Annotated[TenantContext, Depends(require(Permission.INSPECTION_WRITE))]


def inspections(db: Db) -> InspectionsService:
    return InspectionsService(db)


Inspections = Annotated[InspectionsService, Depends(inspections)]


@router.post(
    "/surveys/{survey_id}/inspections",
    status_code=status.HTTP_201_CREATED,
    summary="Start an inspection of a survey (a floor, zone or revisit)",
)
async def create_survey_inspection(
    survey_id: uuid.UUID, body: InspectionCreate, ctx: CanInspect, svc: Inspections, rid: RequestId
) -> InspectionOut:
    return await svc.create_for_survey(ctx, survey_id, body, rid)


@router.post(
    "/loads/{load_id}/inspections",
    status_code=status.HTTP_201_CREATED,
    summary="Start an inspection of an incoming load",
)
async def create_load_inspection(
    load_id: uuid.UUID, body: InspectionCreate, ctx: CanInspect, svc: Inspections, rid: RequestId
) -> InspectionOut:
    return await svc.create_for_load(ctx, load_id, body, rid)


@router.get("/inspections", summary="List inspections")
async def list_inspections(
    ctx: CanRead,
    svc: Inspections,
    survey_id: uuid.UUID | None = None,
    load_id: uuid.UUID | None = None,
    status: InspectionStatus | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[InspectionOut]:
    return await svc.list_inspections(
        ctx,
        survey_id=survey_id,
        load_id=load_id,
        status=status,
        cursor=decode_cursor(cursor),
        limit=limit,
    )


@router.get("/inspections/{inspection_id}", summary="Get an inspection")
async def get_inspection(inspection_id: uuid.UUID, ctx: CanRead, svc: Inspections) -> InspectionOut:
    return await svc.get_inspection(ctx, inspection_id)


@router.patch("/inspections/{inspection_id}", summary="Complete or void an inspection")
async def change_inspection_status(
    inspection_id: uuid.UUID,
    body: InspectionStatusUpdate,
    ctx: CanInspect,
    svc: Inspections,
    rid: RequestId,
) -> InspectionOut:
    return await svc.change_status(ctx, inspection_id, body, rid)
