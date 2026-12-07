"""The dashboard summary (D-053): one request and exact counts, in place of the many
paged list reads the dashboard used to make and count itself."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import get_args

from app.core.db import Database
from app.core.errors import ValidationFailed
from app.core.tenancy import TenantContext, tenant_session
from app.modules.dashboard import repository as repo
from app.modules.dashboard.schemas import WEEKS, DashboardSummary, WeekCount
from app.modules.identity.permissions import Permission, authorize
from app.modules.inspections.schemas import InspectionStatus
from app.modules.loads.schemas import LoadStatus, OriginKind
from app.modules.places.schemas import ProjectStatus

_KEYS = {
    "loads_by_status": get_args(LoadStatus),
    "loads_by_origin": get_args(OriginKind),
    "inspections_by_status": get_args(InspectionStatus),
    "projects_by_status": get_args(ProjectStatus),
}


_ZONE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){0,2}")
# Old names browsers still report, which some PostgreSQL builds no longer ship.
_ALIASES = {
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Rangoon": "Asia/Yangon",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Europe/Kiev": "Europe/Kyiv",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
    "Pacific/Truk": "Pacific/Chuuk",
}


class DashboardService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def summary(self, ctx: TenantContext, tz: str) -> DashboardSummary:
        authorize(ctx, Permission.ORG_READ)
        if not _ZONE_NAME.fullmatch(tz):
            raise ValidationFailed("Unknown time zone: use an IANA name such as Asia/Kolkata.")
        tz = _ALIASES.get(tz, tz)
        async with tenant_session(self.db, ctx) as s:
            # PostgreSQL does the date arithmetic, so it decides which zones it knows. A
            # well-formed name it lacks is counted in UTC, and the answer says so.
            if not await repo.is_time_zone(s, tz):
                tz = "UTC"
            counts = await repo.counts(s, ctx.org_id)
            start, per_week, heat, recent = await repo.load_weeks(s, ctx.org_id, tz, WEEKS)
        weeks = [
            WeekCount(start=d, count=per_week.get(d, 0))
            for d in (start + timedelta(weeks=i) for i in range(WEEKS))
        ]
        return DashboardSummary(
            time_zone=tz,
            weeks=weeks,
            heatmap=heat,
            loads_last_28_days=recent,
            **{k: {v: counts[k].get(v, 0) for v in values} for k, values in _KEYS.items()},
        )
