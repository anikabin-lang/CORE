"""SQL for sites, projects, buildings and surveys.

Every query filters by ``organization_id`` (the tenant context's org); RLS
enforces the same in the database. ``*_for_update`` variants lock the row so
status checks and child inserts cannot race with a status change.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

_SITE = "id, name, kind, address, latitude, longitude, created_at, archived_at"
_PROJECT = (
    "id, site_id, name, reference, status, start_date, end_date, description, "
    "created_at, updated_at"
)
_BUILDING = (
    "b.id, b.project_id, p.site_id, b.name, b.address_or_reference, b.use_type, b.storeys, "
    "b.year_built, b.gross_floor_area_m2, b.notes, b.created_at, b.archived_at"
)
_BUILDING_FROM = (
    "core.building b JOIN core.project p "
    "ON p.organization_id = b.organization_id AND p.id = b.project_id"
)
_SURVEY = (
    "v.id, v.building_id, b.project_id, p.site_id, v.status, v.surveyor_user_id, "
    "v.surveyor_name, v.started_on, v.completed_on, v.summary, v.created_at, v.updated_at"
)
_SURVEY_FROM = (
    "core.pre_demolition_survey v "
    "JOIN core.building b ON b.organization_id = v.organization_id AND b.id = v.building_id "
    "JOIN core.project p ON p.organization_id = b.organization_id AND p.id = b.project_id"
)
_PAGE = "AND (CAST(:cursor AS uuid) IS NULL OR {alias}id < CAST(:cursor AS uuid)) "


def _page(alias: str = "") -> str:
    return _PAGE.format(alias=alias)


async def _one(s: AsyncSession, sql: str, params: dict[str, Any]) -> RowMapping | None:
    return (await s.execute(text(sql), params)).mappings().first()


async def _all(s: AsyncSession, sql: str, params: dict[str, Any]) -> list[RowMapping]:
    return list((await s.execute(text(sql), params)).mappings().all())


# ---------------------------------------------------------------------- sites


async def insert_site(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    row = await _one(
        s,
        "INSERT INTO core.site (id, organization_id, name, kind, address, latitude, longitude, "
        "created_by) VALUES (:id, :org, :name, :kind, :address, :latitude, :longitude, "
        f":created_by) RETURNING {_SITE}",
        {"org": org, **values},
    )
    assert row is not None
    return row


async def get_site(
    s: AsyncSession, org: uuid.UUID, site_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_SITE} FROM core.site WHERE organization_id = :org AND id = :id"
        + (" FOR UPDATE" if lock else ""),
        {"org": org, "id": site_id},
    )


async def list_sites(
    s: AsyncSession, org: uuid.UUID, *, kind: str | None, cursor: uuid.UUID | None, limit: int
) -> list[RowMapping]:
    return await _all(
        s,
        f"SELECT {_SITE} FROM core.site WHERE organization_id = :org "
        "AND (CAST(:kind AS text) IS NULL OR kind = :kind) "
        f"{_page()}ORDER BY id DESC LIMIT :limit",
        {"org": org, "kind": kind, "cursor": cursor, "limit": limit + 1},
    )


# ------------------------------------------------------------------- projects


async def insert_project(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    row = await _one(
        s,
        "INSERT INTO core.project (id, organization_id, site_id, name, reference, start_date, "
        "end_date, description, created_by) VALUES (:id, :org, :site_id, :name, :reference, "
        f":start_date, :end_date, :description, :created_by) RETURNING {_PROJECT}",
        {"org": org, **values},
    )
    assert row is not None
    return row


async def get_project(
    s: AsyncSession, org: uuid.UUID, project_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_PROJECT} FROM core.project WHERE organization_id = :org AND id = :id"
        + (" FOR UPDATE" if lock else ""),
        {"org": org, "id": project_id},
    )


async def list_projects(
    s: AsyncSession,
    org: uuid.UUID,
    *,
    site_id: uuid.UUID | None,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[RowMapping]:
    return await _all(
        s,
        f"SELECT {_PROJECT} FROM core.project WHERE organization_id = :org "
        "AND (CAST(:site AS uuid) IS NULL OR site_id = :site) "
        "AND (CAST(:status AS text) IS NULL OR status = :status) "
        f"{_page()}ORDER BY id DESC LIMIT :limit",
        {"org": org, "site": site_id, "status": status, "cursor": cursor, "limit": limit + 1},
    )


async def set_project_status(
    s: AsyncSession, org: uuid.UUID, project_id: uuid.UUID, status: str
) -> RowMapping:
    row = await _one(
        s,
        "UPDATE core.project SET status = :status, updated_at = now() "
        f"WHERE organization_id = :org AND id = :id RETURNING {_PROJECT}",
        {"org": org, "id": project_id, "status": status},
    )
    assert row is not None
    return row


# ------------------------------------------------------------------ buildings


async def insert_building(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> uuid.UUID:
    row = await _one(
        s,
        "INSERT INTO core.building (id, organization_id, project_id, name, address_or_reference, "
        "use_type, storeys, year_built, gross_floor_area_m2, notes, created_by) VALUES (:id, "
        ":org, :project_id, :name, :address_or_reference, :use_type, :storeys, :year_built, "
        ":gross_floor_area_m2, :notes, :created_by) RETURNING id",
        {"org": org, **values},
    )
    assert row is not None
    building_id: uuid.UUID = row["id"]
    return building_id


async def get_building(
    s: AsyncSession, org: uuid.UUID, building_id: uuid.UUID
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_BUILDING} FROM {_BUILDING_FROM} WHERE b.organization_id = :org AND b.id = :id",
        {"org": org, "id": building_id},
    )


async def building_project_for_update(
    s: AsyncSession, org: uuid.UUID, building_id: uuid.UUID
) -> RowMapping | None:
    """The building's project status, locking the project row."""
    return await _one(
        s,
        f"SELECT p.id AS project_id, p.status AS project_status FROM {_BUILDING_FROM} "
        "WHERE b.organization_id = :org AND b.id = :id FOR UPDATE OF p",
        {"org": org, "id": building_id},
    )


async def list_buildings(
    s: AsyncSession, org: uuid.UUID, project_id: uuid.UUID, cursor: uuid.UUID | None, limit: int
) -> list[RowMapping]:
    return await _all(
        s,
        f"SELECT {_BUILDING} FROM {_BUILDING_FROM} "
        "WHERE b.organization_id = :org AND b.project_id = :project "
        f"{_page('b.')}ORDER BY b.id DESC LIMIT :limit",
        {"org": org, "project": project_id, "cursor": cursor, "limit": limit + 1},
    )


# -------------------------------------------------------------------- surveys


async def is_active_member(s: AsyncSession, org: uuid.UUID, user_id: uuid.UUID) -> bool:
    row = await _one(
        s,
        "SELECT 1 FROM core.membership WHERE organization_id = :org AND user_id = :user "
        "AND status = 'active'",
        {"org": org, "user": user_id},
    )
    return row is not None


async def insert_survey(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> uuid.UUID:
    row = await _one(
        s,
        "INSERT INTO core.pre_demolition_survey (id, organization_id, building_id, "
        "surveyor_user_id, surveyor_name, started_on, summary, created_by) VALUES (:id, :org, "
        ":building_id, :surveyor_user_id, :surveyor_name, :started_on, :summary, :created_by) "
        "RETURNING id",
        {"org": org, **values},
    )
    assert row is not None
    survey_id: uuid.UUID = row["id"]
    return survey_id


async def get_survey(
    s: AsyncSession, org: uuid.UUID, survey_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_SURVEY} FROM {_SURVEY_FROM} WHERE v.organization_id = :org AND v.id = :id"
        + (" FOR UPDATE OF v" if lock else ""),
        {"org": org, "id": survey_id},
    )


async def list_surveys(
    s: AsyncSession, org: uuid.UUID, building_id: uuid.UUID, cursor: uuid.UUID | None, limit: int
) -> list[RowMapping]:
    return await _all(
        s,
        f"SELECT {_SURVEY} FROM {_SURVEY_FROM} "
        "WHERE v.organization_id = :org AND v.building_id = :building "
        f"{_page('v.')}ORDER BY v.id DESC LIMIT :limit",
        {"org": org, "building": building_id, "cursor": cursor, "limit": limit + 1},
    )


async def set_survey_status(
    s: AsyncSession,
    org: uuid.UUID,
    survey_id: uuid.UUID,
    status: str,
    completed_on: Any = None,
) -> None:
    await s.execute(
        text(
            "UPDATE core.pre_demolition_survey SET status = :status, completed_on = :completed_on, "
            "updated_at = now() WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": survey_id, "status": status, "completed_on": completed_on},
    )
