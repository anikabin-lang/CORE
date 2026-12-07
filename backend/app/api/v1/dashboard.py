"""The dashboard summary: /api/v1/orgs/{org_id}/dashboard (D-053)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import Db, require
from app.core.tenancy import TenantContext
from app.modules.dashboard.schemas import DashboardSummary
from app.modules.dashboard.service import DashboardService
from app.modules.identity.permissions import Permission

router = APIRouter(prefix="/orgs/{org_id}", tags=["dashboard"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]


def dashboard(db: Db) -> DashboardService:
    return DashboardService(db)


@router.get("/dashboard", summary="Exact counts and weekly load figures for the dashboard")
async def get_dashboard(
    ctx: CanRead,
    svc: Annotated[DashboardService, Depends(dashboard)],
    response: Response,
    tz: Annotated[str, Query(min_length=1, max_length=64, description="IANA time zone")] = "UTC",
) -> DashboardSummary:
    # Tenant data: never stored by shared caches; the browser may reuse it briefly.
    response.headers["Cache-Control"] = "private, max-age=15"
    return await svc.summary(ctx, tz)
