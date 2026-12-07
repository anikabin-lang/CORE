"""Aggregate SQL for the dashboard. Every query is organisation-scoped and runs inside a
tenant session, so row-level security applies as well (D-053)."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_COUNTS = text(
    "SELECT 'loads_by_status' AS k, status AS v, count(*) AS n FROM core.incoming_load "
    "  WHERE organization_id = :org GROUP BY status "
    "UNION ALL "
    "SELECT 'loads_by_origin', origin_kind, count(*) FROM core.incoming_load "
    "  WHERE organization_id = :org GROUP BY origin_kind "
    "UNION ALL "
    "SELECT 'inspections_by_status', status, count(*) FROM core.inspection "
    "  WHERE organization_id = :org GROUP BY status "
    "UNION ALL "
    "SELECT 'projects_by_status', status, count(*) FROM core.project "
    "  WHERE organization_id = :org GROUP BY status"
)
BREAKDOWNS = ("loads_by_status", "loads_by_origin", "inspections_by_status", "projects_by_status")


async def is_time_zone(s: AsyncSession, tz: str) -> bool:
    found = await s.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_timezone_names WHERE name = :tz)"),
        {"tz": tz},
    )
    return bool(found.scalar_one())


async def counts(s: AsyncSession, org: uuid.UUID) -> dict[str, dict[str, int]]:
    """All four breakdowns in one round trip."""
    out: dict[str, dict[str, int]] = {name: {} for name in BREAKDOWNS}
    for k, v, n in await s.execute(_COUNTS, {"org": org}):
        out[k][v] = n
    return out


async def load_weeks(
    s: AsyncSession, org: uuid.UUID, tz: str, weeks: int
) -> tuple[date, dict[date, int], list[list[int]], int]:
    """Loads received per local week, per (part of day, weekday), and in the last 28 days."""
    window = await s.execute(
        text(
            "SELECT (date_trunc('week', now() AT TIME ZONE :tz) "
            "        - make_interval(weeks => :back))::date"
        ),
        {"tz": tz, "back": weeks - 1},
    )
    start: date = window.scalar_one()
    rows = await s.execute(
        text(
            "WITH l AS ("
            "  SELECT received_at, received_at AT TIME ZONE :tz AS local "
            "  FROM core.incoming_load "
            "  WHERE organization_id = :org AND received_at AT TIME ZONE :tz >= :start"
            ") "
            "SELECT 'w' AS k, date_trunc('week', local)::date AS a, 0 AS b, count(*) AS n "
            "  FROM l GROUP BY 2 "
            "UNION ALL "
            "SELECT 'h', NULL, (floor(extract(hour FROM local) / 6) * 10 "
            "                   + extract(isodow FROM local) - 1)::int, count(*) "
            "  FROM l GROUP BY 3 "
            "UNION ALL "
            "SELECT 'r', NULL, 0, count(*) FROM core.incoming_load "
            "  WHERE organization_id = :org AND received_at >= now() - interval '28 days'"
        ),
        {"org": org, "tz": tz, "start": start},
    )
    per_week: dict[date, int] = {}
    heat = [[0] * 7 for _ in range(4)]
    recent = 0
    for k, a, b, n in rows:
        if k == "w":
            per_week[a] = n
        elif k == "h":
            heat[b // 10][b % 10] = n
        else:
            recent = n
    return start, per_week, heat, recent
