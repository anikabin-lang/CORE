"""Guided project and inspection starter endpoints (UX-2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from app.api.deps import Db, RequestId, require
from app.core.tenancy import TenantContext
from app.modules.guided.schemas import GuidedInspectionCreate, GuidedInspectionOut
from app.modules.guided.service import GuidedInspectionService
from app.modules.identity.permissions import Permission

router = APIRouter(prefix="/orgs/{org_id}", tags=["guided"])

CanStart = Annotated[TenantContext, Depends(require(Permission.INSPECTION_WRITE))]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def guided_service(db: Db) -> GuidedInspectionService:
    return GuidedInspectionService(db)


Guided = Annotated[GuidedInspectionService, Depends(guided_service)]


@router.post(
    "/guided-inspections",
    status_code=status.HTTP_201_CREATED,
    summary="Create a project and open inspection in one step (Idempotency-Key required)",
)
async def create_guided_inspection(
    request: Request,
    body: GuidedInspectionCreate,
    ctx: CanStart,
    svc: Guided,
    rid: RequestId,
    idempotency_key: IdempotencyKey = None,
) -> GuidedInspectionOut:
    return await svc.create(
        ctx, body, idempotency_key=idempotency_key, path=request.url.path, rid=rid
    )
