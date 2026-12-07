"""The dashboard summary: exact counts and the weekly load figures, in one response (D-053)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from app.modules.inspections.schemas import InspectionStatus
from app.modules.loads.schemas import LoadStatus, OriginKind
from app.modules.places.schemas import ProjectStatus

WEEKS = 12
DAY_PARTS = 4  # 00-06, 06-12, 12-18, 18-24 (local time)


class WeekCount(BaseModel):
    start: date  # Monday of the week, in the requested time zone
    count: int


class DashboardSummary(BaseModel):
    """Every figure is an exact count of the organisation's rows; nothing is estimated."""

    time_zone: str
    loads_by_status: dict[LoadStatus, int]
    loads_by_origin: dict[OriginKind, int]
    inspections_by_status: dict[InspectionStatus, int]
    projects_by_status: dict[ProjectStatus, int]
    weeks: list[WeekCount]  # WEEKS entries, oldest first, ending with the current week
    heatmap: list[list[int]]  # [DAY_PARTS][7]: loads received by part of day x weekday (Mon=0)
    loads_last_28_days: int
