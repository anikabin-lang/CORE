"""Component inventory: /api/v1/orgs/{org_id}/surveys/{id}/inventory-items and
/inventory-items/{id} (API_CONTRACTS.md, D-028). Writes are explicit human
actions and need ``inventory.write``; reads need ``org.read``."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import Db, RequestId, require
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.inventory.schemas import (
    EvidenceCreate,
    ItemCreate,
    ItemOut,
    ItemStatus,
    ItemUpdate,
    WithdrawRequest,
)
from app.modules.inventory.service import InventoryService

router = APIRouter(prefix="/orgs/{org_id}", tags=["inventory"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanWrite = Annotated[TenantContext, Depends(require(Permission.INVENTORY_WRITE))]


def inventory_service(db: Db) -> InventoryService:
    return InventoryService(db)


Inventory = Annotated[InventoryService, Depends(inventory_service)]


@router.post(
    "/surveys/{survey_id}/inventory-items",
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft inventory item from a reviewed detection, or manually",
)
async def create_item(
    survey_id: uuid.UUID, body: ItemCreate, ctx: CanWrite, svc: Inventory, rid: RequestId
) -> ItemOut:
    return await svc.create(ctx, survey_id, body, rid)


@router.get("/surveys/{survey_id}/inventory-items", summary="List a survey's inventory")
async def list_items(
    survey_id: uuid.UUID,
    ctx: CanRead,
    svc: Inventory,
    status_: Annotated[ItemStatus | None, Query(alias="status")] = None,
    category: str | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[ItemOut]:
    return await svc.list_items(
        ctx, survey_id, status=status_, category=category, cursor=decode_cursor(cursor), limit=limit
    )


@router.get("/inventory-items/{item_id}", summary="Get an inventory item with its evidence")
async def get_item(item_id: uuid.UUID, ctx: CanRead, svc: Inventory) -> ItemOut:
    return await svc.get(ctx, item_id)


@router.patch("/inventory-items/{item_id}", summary="Edit an item's descriptive fields")
async def update_item(
    item_id: uuid.UUID, body: ItemUpdate, ctx: CanWrite, svc: Inventory, rid: RequestId
) -> ItemOut:
    return await svc.update(ctx, item_id, body, rid)


@router.post(
    "/inventory-items/{item_id}/evidence",
    status_code=status.HTTP_201_CREATED,
    summary="Add supporting evidence (another photograph or reviewed detection)",
)
async def add_evidence(
    item_id: uuid.UUID, body: EvidenceCreate, ctx: CanWrite, svc: Inventory, rid: RequestId
) -> ItemOut:
    return await svc.add_evidence(ctx, item_id, body, rid)


@router.post("/inventory-items/{item_id}/confirm", summary="Confirm a draft item")
async def confirm_item(
    item_id: uuid.UUID, ctx: CanWrite, svc: Inventory, rid: RequestId
) -> ItemOut:
    return await svc.confirm(ctx, item_id, rid)


@router.post("/inventory-items/{item_id}/withdraw", summary="Withdraw an item (with a reason)")
async def withdraw_item(
    item_id: uuid.UUID, body: WithdrawRequest, ctx: CanWrite, svc: Inventory, rid: RequestId
) -> ItemOut:
    return await svc.withdraw(ctx, item_id, body, rid)
