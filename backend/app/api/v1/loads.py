"""Incoming loads and weighbridge records: /api/v1/orgs/{org_id}/loads…"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import Db, RequestId, require
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.loads.schemas import (
    LoadCreate,
    LoadDetail,
    LoadOut,
    LoadStatus,
    LoadStatusUpdate,
    OriginKind,
    WeighbridgeCreate,
    WeighbridgeOut,
)
from app.modules.loads.service import LoadsService

router = APIRouter(prefix="/orgs/{org_id}", tags=["loads"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanWriteLoads = Annotated[TenantContext, Depends(require(Permission.LOAD_WRITE))]


def loads(db: Db) -> LoadsService:
    return LoadsService(db)


Loads = Annotated[LoadsService, Depends(loads)]


@router.post(
    "/loads",
    status_code=status.HTTP_201_CREATED,
    summary="Record an incoming load (origin, optional first weighbridge ticket)",
)
async def create_load(
    body: LoadCreate, ctx: CanWriteLoads, svc: Loads, rid: RequestId
) -> LoadDetail:
    return await svc.create_load(ctx, body, rid)


@router.get("/loads", summary="List incoming loads")
async def list_loads(
    ctx: CanRead,
    svc: Loads,
    site_id: uuid.UUID | None = None,
    status: LoadStatus | None = None,
    origin_kind: OriginKind | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[LoadOut]:
    return await svc.list_loads(
        ctx,
        site_id=site_id,
        status=status,
        origin_kind=origin_kind,
        cursor=decode_cursor(cursor),
        limit=limit,
    )


@router.get("/loads/{load_id}", summary="Get a load with its weighbridge records")
async def get_load(load_id: uuid.UUID, ctx: CanRead, svc: Loads) -> LoadDetail:
    return await svc.get_load(ctx, load_id)


@router.patch("/loads/{load_id}", summary="Change a load's status")
async def change_load_status(
    load_id: uuid.UUID, body: LoadStatusUpdate, ctx: CanWriteLoads, svc: Loads, rid: RequestId
) -> LoadOut:
    return await svc.change_status(ctx, load_id, body, rid)


@router.post(
    "/loads/{load_id}/weighbridge-records",
    status_code=status.HTTP_201_CREATED,
    summary="Record a weighbridge ticket, or a correction that supersedes one",
)
async def record_weighbridge(
    load_id: uuid.UUID, body: WeighbridgeCreate, ctx: CanWriteLoads, svc: Loads, rid: RequestId
) -> WeighbridgeOut:
    return await svc.record_weighbridge(ctx, load_id, body, rid)


@router.get("/loads/{load_id}/weighbridge-records", summary="All weighbridge records of a load")
async def list_weighbridge(load_id: uuid.UUID, ctx: CanRead, svc: Loads) -> list[WeighbridgeOut]:
    return await svc.list_weighbridge(ctx, load_id)
