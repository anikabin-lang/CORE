"""SQL for incoming loads and weighbridge records (tenant-scoped, see places)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

_LOAD = (
    "id, site_id, reference, received_at, status, notes, origin_kind, origin_project_id, "
    "origin_org_name, origin_site_address, origin_contact, origin_external_ref, "
    "generator_registration_no, transport_document_no, vehicle_registration, haulier, "
    "declared_material, declared_source_activity, origin_declared_by, origin_recorded_by, "
    "origin_recorded_at, created_at, updated_at"
)
_RECORD = (
    "w.id, w.incoming_load_id, w.gross_kg, w.tare_kg, w.net_kg, w.entered_unit, "
    "w.ticket_reference, w.measured_at, w.source, w.supersedes_id, w.correction_reason, "
    "w.recorded_by, w.created_at, n.id AS superseded_by_id"
)
_RECORD_FROM = (
    "core.weighbridge_record w LEFT JOIN core.weighbridge_record n "
    "ON n.organization_id = w.organization_id AND n.supersedes_id = w.id"
)


async def _one(s: AsyncSession, sql: str, params: dict[str, Any]) -> RowMapping | None:
    return (await s.execute(text(sql), params)).mappings().first()


async def insert_load(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    row = await _one(
        s,
        "INSERT INTO core.incoming_load (id, organization_id, site_id, reference, received_at, "
        "notes, origin_kind, origin_project_id, origin_org_name, origin_site_address, "
        "origin_contact, origin_external_ref, generator_registration_no, transport_document_no, "
        "vehicle_registration, haulier, declared_material, declared_source_activity, "
        "origin_declared_by, origin_recorded_by, origin_recorded_at, created_by) VALUES (:id, "
        ":org, :site_id, :reference, COALESCE(:received_at, now()), :notes, :origin_kind, "
        ":origin_project_id, :origin_org_name, :origin_site_address, :origin_contact, "
        ":origin_external_ref, :generator_registration_no, :transport_document_no, "
        ":vehicle_registration, :haulier, :declared_material, :declared_source_activity, "
        ":origin_declared_by, :origin_recorded_by, now(), :created_by) "
        f"RETURNING {_LOAD}",
        {"org": org, **values},
    )
    assert row is not None
    return row


async def get_load(
    s: AsyncSession, org: uuid.UUID, load_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_LOAD} FROM core.incoming_load WHERE organization_id = :org AND id = :id"
        + (" FOR UPDATE" if lock else ""),
        {"org": org, "id": load_id},
    )


async def list_loads(
    s: AsyncSession,
    org: uuid.UUID,
    *,
    site_id: uuid.UUID | None,
    status: str | None,
    origin_kind: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[RowMapping]:
    rows = await s.execute(
        text(
            f"SELECT {_LOAD} FROM core.incoming_load WHERE organization_id = :org "
            "AND (CAST(:site AS uuid) IS NULL OR site_id = :site) "
            "AND (CAST(:status AS text) IS NULL OR status = :status) "
            "AND (CAST(:origin AS text) IS NULL OR origin_kind = :origin) "
            "AND (CAST(:cursor AS uuid) IS NULL OR id < CAST(:cursor AS uuid)) "
            "ORDER BY id DESC LIMIT :limit"
        ),
        {
            "org": org,
            "site": site_id,
            "status": status,
            "origin": origin_kind,
            "cursor": cursor,
            "limit": limit + 1,
        },
    )
    return list(rows.mappings().all())


async def set_load_status(s: AsyncSession, org: uuid.UUID, load_id: uuid.UUID, status: str) -> None:
    await s.execute(
        text(
            "UPDATE core.incoming_load SET status = :status, updated_at = now() "
            "WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": load_id, "status": status},
    )


# ---------------------------------------------------------------- weighbridge


async def insert_record(s: AsyncSession, org: uuid.UUID, values: dict[str, Any]) -> None:
    await s.execute(
        text(
            "INSERT INTO core.weighbridge_record (id, organization_id, incoming_load_id, gross_kg, "
            "tare_kg, net_kg, entered_unit, ticket_reference, measured_at, source, supersedes_id, "
            "correction_reason, recorded_by) VALUES (:id, :org, :load_id, :gross_kg, :tare_kg, "
            ":net_kg, :entered_unit, :ticket_reference, :measured_at, 'manual', :supersedes_id, "
            ":correction_reason, :recorded_by)"
        ),
        {"org": org, **values},
    )


async def get_record(
    s: AsyncSession, org: uuid.UUID, load_id: uuid.UUID, record_id: uuid.UUID
) -> RowMapping | None:
    return await _one(
        s,
        f"SELECT {_RECORD} FROM {_RECORD_FROM} WHERE w.organization_id = :org "
        "AND w.incoming_load_id = :load AND w.id = :id",
        {"org": org, "load": load_id, "id": record_id},
    )


async def list_records(s: AsyncSession, org: uuid.UUID, load_id: uuid.UUID) -> list[RowMapping]:
    """Every record of the load, oldest measurement first (history is kept)."""
    rows = await s.execute(
        text(
            f"SELECT {_RECORD} FROM {_RECORD_FROM} WHERE w.organization_id = :org "
            "AND w.incoming_load_id = :load ORDER BY w.measured_at, w.id"
        ),
        {"org": org, "load": load_id},
    )
    return list(rows.mappings().all())
