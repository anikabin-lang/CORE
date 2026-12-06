"""Business rules for incoming loads and weighbridge records.

* Origin (D-018): declared, free text, plus a same-organisation project for
  ``own_project``. Nothing here can reference another organisation's rows.
* Weighbridge records are append-only. A correction is a new record that
  supersedes one record of the same load; the original stays as it was.
* Status moves follow ``lifecycle.LOAD``; the inspections service moves a
  load to ``inspecting`` when an inspection starts.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.db import Database
from app.core.db_errors import constraint_name
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, page
from app.core.tenancy import TenantContext, tenant_session
from app.modules import lifecycle
from app.modules.common import unknown_reference
from app.modules.identity.permissions import Permission, authorize
from app.modules.loads import repository as repo
from app.modules.loads.schemas import (
    LoadCreate,
    LoadDetail,
    LoadOut,
    LoadStatusUpdate,
    OriginOut,
    WeighbridgeCreate,
    WeighbridgeOut,
)
from app.modules.places import repository as places_repo

# Clock skew allowed for a measurement "now" on a device.
FUTURE_TOLERANCE = timedelta(minutes=5)


def load_out(row: RowMapping) -> LoadOut:
    return LoadOut(
        id=row["id"],
        site_id=row["site_id"],
        reference=row["reference"],
        received_at=row["received_at"],
        status=row["status"],
        notes=row["notes"],
        origin=OriginOut(
            kind=row["origin_kind"],
            project_id=row["origin_project_id"],
            org_name=row["origin_org_name"],
            site_address=row["origin_site_address"],
            contact=row["origin_contact"],
            external_ref=row["origin_external_ref"],
            generator_registration_no=row["generator_registration_no"],
            transport_document_no=row["transport_document_no"],
            vehicle_registration=row["vehicle_registration"],
            haulier=row["haulier"],
            declared_material=row["declared_material"],
            declared_source_activity=row["declared_source_activity"],
            declared_by=row["origin_declared_by"],
            recorded_by=row["origin_recorded_by"],
            recorded_at=row["origin_recorded_at"],
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def record_out(row: RowMapping) -> WeighbridgeOut:
    return WeighbridgeOut(
        id=row["id"],
        load_id=row["incoming_load_id"],
        gross_kg=row["gross_kg"],
        tare_kg=row["tare_kg"],
        net_kg=row["net_kg"],
        entered_unit=row["entered_unit"],
        ticket_reference=row["ticket_reference"],
        measured_at=row["measured_at"],
        source=row["source"],
        supersedes_id=row["supersedes_id"],
        superseded_by_id=row["superseded_by_id"],
        is_current=row["superseded_by_id"] is None,
        correction_reason=row["correction_reason"],
        recorded_by=row["recorded_by"],
        created_at=row["created_at"],
    )


def _id(row: RowMapping) -> uuid.UUID:
    value: uuid.UUID = row["id"]
    return value


class LoadsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create_load(
        self, ctx: TenantContext, body: LoadCreate, rid: str | None
    ) -> LoadDetail:
        authorize(ctx, Permission.LOAD_WRITE)
        if body.weighbridge is not None:
            _check_measured_at(body.weighbridge)
        origin = body.origin
        load_id = uuid.uuid7()
        try:
            async with tenant_session(self.db, ctx) as s:
                site = await places_repo.get_site(s, ctx.org_id, body.site_id, lock=True)
                if site is None:
                    raise unknown_reference("site_id", "site")
                if site["archived_at"] is not None:
                    raise Conflict("The site is archived.")
                if origin.project_id is not None and (
                    await places_repo.get_project(s, ctx.org_id, origin.project_id) is None
                ):
                    raise unknown_reference("origin.project_id", "project")
                row = await repo.insert_load(
                    s,
                    ctx.org_id,
                    {
                        "id": load_id,
                        "site_id": body.site_id,
                        "reference": body.reference,
                        "received_at": body.received_at,
                        "notes": body.notes,
                        "origin_kind": origin.kind,
                        "origin_project_id": origin.project_id,
                        "origin_org_name": origin.org_name,
                        "origin_site_address": origin.site_address,
                        "origin_contact": origin.contact,
                        "origin_external_ref": origin.external_ref,
                        "generator_registration_no": origin.generator_registration_no,
                        "transport_document_no": origin.transport_document_no,
                        "vehicle_registration": origin.vehicle_registration,
                        "haulier": origin.haulier,
                        "declared_material": origin.declared_material,
                        "declared_source_activity": origin.declared_source_activity,
                        "origin_declared_by": origin.declared_by,
                        "origin_recorded_by": ctx.user_id,
                        "created_by": ctx.user_id,
                    },
                )
                # Contacts and vehicle registrations stay out of the audit record.
                await record_audit(
                    s,
                    ctx,
                    action="load.created",
                    entity_type="incoming_load",
                    entity_id=load_id,
                    changes={
                        "reference": body.reference,
                        "site_id": body.site_id,
                        "origin_kind": origin.kind,
                        "origin_project_id": origin.project_id,
                    },
                    request_id=rid,
                )
                if body.weighbridge is not None:
                    await self._insert_record(s, ctx, load_id, body.weighbridge, rid)
                records = await repo.list_records(s, ctx.org_id, load_id)
        except IntegrityError as exc:
            if constraint_name(exc) == "incoming_load_reference_key":
                raise Conflict("A load with this reference already exists.") from None
            raise
        return LoadDetail(
            **load_out(row).model_dump(), weighbridge_records=[record_out(r) for r in records]
        )

    async def get_load(self, ctx: TenantContext, load_id: uuid.UUID) -> LoadDetail:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_load(s, ctx.org_id, load_id)
            if row is None:
                raise NotFound("Load not found.")
            records = await repo.list_records(s, ctx.org_id, load_id)
        return LoadDetail(
            **load_out(row).model_dump(), weighbridge_records=[record_out(r) for r in records]
        )

    async def list_loads(
        self,
        ctx: TenantContext,
        *,
        site_id: uuid.UUID | None,
        status: str | None,
        origin_kind: str | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[LoadOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            rows = await repo.list_loads(
                s,
                ctx.org_id,
                site_id=site_id,
                status=status,
                origin_kind=origin_kind,
                cursor=cursor,
                limit=limit,
            )
        return page(rows, limit, load_out, _id)

    async def change_status(
        self, ctx: TenantContext, load_id: uuid.UUID, body: LoadStatusUpdate, rid: str | None
    ) -> LoadOut:
        authorize(ctx, Permission.LOAD_WRITE)
        async with tenant_session(self.db, ctx) as s:
            current = await repo.get_load(s, ctx.org_id, load_id, lock=True)
            if current is None:
                raise NotFound("Load not found.")
            lifecycle.check_move(lifecycle.LOAD, "load", current["status"], body.status)
            await repo.set_load_status(s, ctx.org_id, load_id, body.status)
            await record_audit(
                s,
                ctx,
                action="load.status_changed",
                entity_type="incoming_load",
                entity_id=load_id,
                changes={"status_from": current["status"], "status_to": body.status},
                request_id=rid,
            )
            row = await repo.get_load(s, ctx.org_id, load_id)
        assert row is not None
        return load_out(row)

    # ------------------------------------------------------------ weighbridge

    async def record_weighbridge(
        self, ctx: TenantContext, load_id: uuid.UUID, body: WeighbridgeCreate, rid: str | None
    ) -> WeighbridgeOut:
        authorize(ctx, Permission.LOAD_WRITE)
        _check_measured_at(body)
        try:
            async with tenant_session(self.db, ctx) as s:
                if await repo.get_load(s, ctx.org_id, load_id, lock=True) is None:
                    raise NotFound("Load not found.")
                if body.supersedes_id is not None:
                    previous = await repo.get_record(s, ctx.org_id, load_id, body.supersedes_id)
                    if previous is None:
                        raise unknown_reference("supersedes_id", "weighbridge record of this load")
                    if previous["superseded_by_id"] is not None:
                        raise Conflict("That record has already been corrected.")
                record_id = await self._insert_record(s, ctx, load_id, body, rid)
                row = await repo.get_record(s, ctx.org_id, load_id, record_id)
        except IntegrityError as exc:
            if constraint_name(exc) == "weighbridge_record_superseded_once_key":
                raise Conflict("That record has already been corrected.") from None
            raise
        assert row is not None
        return record_out(row)

    async def list_weighbridge(
        self, ctx: TenantContext, load_id: uuid.UUID
    ) -> list[WeighbridgeOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            if await repo.get_load(s, ctx.org_id, load_id) is None:
                raise NotFound("Load not found.")
            rows = await repo.list_records(s, ctx.org_id, load_id)
        return [record_out(r) for r in rows]

    async def _insert_record(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        load_id: uuid.UUID,
        body: WeighbridgeCreate,
        rid: str | None,
    ) -> uuid.UUID:
        return await insert_weighbridge_record(s, ctx, load_id, body, rid)


async def insert_weighbridge_record(
    s: AsyncSession,
    ctx: TenantContext,
    load_id: uuid.UUID,
    body: WeighbridgeCreate,
    rid: str | None,
) -> uuid.UUID:
    gross, tare, net = body.kilograms()
    record_id = uuid.uuid7()
    values: dict[str, Any] = {
        "id": record_id,
        "load_id": load_id,
        "gross_kg": gross,
        "tare_kg": tare,
        "net_kg": net,
        "entered_unit": body.unit,
        "ticket_reference": body.ticket_reference,
        "measured_at": body.measured_at,
        "supersedes_id": body.supersedes_id,
        "correction_reason": body.correction_reason,
        "recorded_by": ctx.user_id,
    }
    await repo.insert_record(s, ctx.org_id, values)
    await record_audit(
        s,
        ctx,
        action="weighbridge.corrected" if body.supersedes_id else "weighbridge.recorded",
        entity_type="weighbridge_record",
        entity_id=record_id,
        changes={
            "incoming_load_id": load_id,
            "net_kg": net,
            "gross_kg": gross,
            "tare_kg": tare,
            "entered_unit": body.unit,
            "supersedes_id": body.supersedes_id,
        },
        request_id=rid,
    )
    return record_id


def _check_measured_at(body: WeighbridgeCreate) -> None:
    if body.measured_at > datetime.now(UTC) + FUTURE_TOLERANCE:
        raise ValidationFailed(
            "measured_at is in the future.",
            errors=[{"field": "measured_at", "message": "in the future"}],
        )
