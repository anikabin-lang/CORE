"""Atomic guided setup for Before-demolition and After-demolition inspections."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import idempotency
from app.core.audit import record_audit
from app.core.db import Database
from app.core.db_errors import constraint_name
from app.core.errors import Conflict, ValidationFailed
from app.core.tenancy import TenantContext, tenant_session
from app.modules import lifecycle
from app.modules.common import unknown_reference
from app.modules.guided.schemas import GuidedInspectionCreate, GuidedInspectionOut
from app.modules.identity.permissions import Permission, authorize
from app.modules.inspections import repository as inspections_repo
from app.modules.inspections.schemas import InspectionOut
from app.modules.loads import repository as loads_repo
from app.modules.loads.service import _check_measured_at, insert_weighbridge_record
from app.modules.places import repository as places_repo


def _site_name(location: str) -> str:
    first_line = location.splitlines()[0].strip()
    return (first_line or location)[:200]


def _default_load_ref() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return f"LOAD-{stamp}-{uuid.uuid4().hex[:8].upper()}"


async def _status_audit(
    s: AsyncSession,
    ctx: TenantContext,
    what: str,
    entity_type: str,
    entity_id: uuid.UUID,
    old: str,
    new: str,
    rid: str | None,
) -> None:
    await record_audit(
        s,
        ctx,
        action=f"{what}.status_changed",
        entity_type=entity_type,
        entity_id=entity_id,
        changes={"status_from": old, "status_to": new},
        request_id=rid,
    )


class GuidedInspectionService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(
        self,
        ctx: TenantContext,
        body: GuidedInspectionCreate,
        *,
        idempotency_key: str | None,
        path: str,
        rid: str | None = None,
    ) -> GuidedInspectionOut:
        _authorize_guided(ctx, body)
        if body.weighbridge is not None:
            _check_measured_at(body.weighbridge)
        key = idempotency.validate_key(idempotency_key)
        digest = idempotency.request_hash("POST", path, body.model_dump(mode="json"))

        try:
            async with tenant_session(self.db, ctx) as s:
                stored = await idempotency.begin(s, ctx, key, digest)
                if stored is not None:
                    return GuidedInspectionOut.model_validate(stored)

                site_id, project_id, project_name, site_address = await _resolve_site_and_project(
                    s, ctx, body, rid
                )

                if body.workflow_type == "before_demolition":
                    out = await _create_before_demolition(
                        s,
                        ctx,
                        body,
                        site_id=site_id,
                        project_id=project_id,
                        project_name=project_name,
                        rid=rid,
                    )
                else:
                    out = await _create_after_demolition(
                        s,
                        ctx,
                        body,
                        site_id=site_id,
                        project_id=project_id,
                        site_address=site_address,
                        rid=rid,
                    )

                await idempotency.finish(s, ctx, key, 201, out.model_dump(mode="json"))
                return out
        except IntegrityError as exc:
            if constraint_name(exc) == "incoming_load_reference_key":
                raise Conflict("A load with this reference already exists.") from None
            raise


def _authorize_guided(ctx: TenantContext, body: GuidedInspectionCreate) -> None:
    authorize(ctx, Permission.INSPECTION_WRITE)
    if body.workflow_type == "before_demolition":
        authorize(ctx, Permission.PROJECT_WRITE)
        if body.project_id is None and body.site_id is None:
            authorize(ctx, Permission.SITE_WRITE)
    else:
        authorize(ctx, Permission.LOAD_WRITE)
        if body.project_id is None:
            authorize(ctx, Permission.PROJECT_WRITE)
            if body.site_id is None:
                authorize(ctx, Permission.SITE_WRITE)


async def _resolve_site_and_project(
    s: AsyncSession, ctx: TenantContext, body: GuidedInspectionCreate, rid: str | None
) -> tuple[uuid.UUID, uuid.UUID, str, str | None]:
    if body.project_id is not None:
        project = await places_repo.get_project(s, ctx.org_id, body.project_id, lock=True)
        if project is None:
            raise unknown_reference("project_id", "project")
        if project["status"] not in lifecycle.PROJECT_ACCEPTS_CHILDREN:
            raise Conflict(f"A {project['status']} project accepts no new inspections.")
        if body.workflow_type == "before_demolition" and body.site_id not in (
            None,
            project["site_id"],
        ):
            raise ValidationFailed(
                "site_id must match the selected project's site.",
                errors=[{"field": "site_id", "message": "must match project's site"}],
            )
        target_site_id: uuid.UUID = body.site_id or project["site_id"]
        site = await places_repo.get_site(s, ctx.org_id, target_site_id, lock=True)
        if site is None:
            raise unknown_reference("site_id", "site")
        if site["archived_at"] is not None:
            raise Conflict("The site is archived.")
        return target_site_id, project["id"], project["name"], body.location or site["address"]

    if body.site_id is not None:
        site = await places_repo.get_site(s, ctx.org_id, body.site_id, lock=True)
        if site is None:
            raise unknown_reference("site_id", "site")
        if site["archived_at"] is not None:
            raise Conflict("The site is archived.")
        site_id: uuid.UUID = site["id"]
        site_address: str | None = body.location or site["address"]
    else:
        assert body.location is not None
        site_id = uuid.uuid7()
        kind = (
            "demolition_site" if body.workflow_type == "before_demolition" else "recovery_facility"
        )
        site_row = await places_repo.insert_site(
            s,
            ctx.org_id,
            {
                "id": site_id,
                "name": _site_name(body.location),
                "kind": kind,
                "address": body.location,
                "latitude": None,
                "longitude": None,
                "created_by": ctx.user_id,
            },
        )
        await record_audit(
            s,
            ctx,
            action="site.created",
            entity_type="site",
            entity_id=site_id,
            changes={"name": site_row["name"], "kind": kind},
            request_id=rid,
        )
        site_address = body.location

    assert body.project_name is not None
    project_id = uuid.uuid7()
    project_row = await places_repo.insert_project(
        s,
        ctx.org_id,
        {
            "id": project_id,
            "site_id": site_id,
            "name": body.project_name,
            "reference": None,
            "start_date": datetime.now(UTC).date(),
            "end_date": None,
            "description": None,
            "created_by": ctx.user_id,
        },
    )
    project_row = await places_repo.set_project_status(s, ctx.org_id, project_id, "active")
    await record_audit(
        s,
        ctx,
        action="project.created",
        entity_type="project",
        entity_id=project_id,
        changes={"site_id": site_id, "name": project_row["name"], "status": "active"},
        request_id=rid,
    )
    return site_id, project_id, project_row["name"], site_address


async def _create_before_demolition(
    s: AsyncSession,
    ctx: TenantContext,
    body: GuidedInspectionCreate,
    *,
    site_id: uuid.UUID,
    project_id: uuid.UUID,
    project_name: str,
    rid: str | None,
) -> GuidedInspectionOut:
    building_id = await places_repo.insert_building(
        s,
        ctx.org_id,
        {
            "id": uuid.uuid7(),
            "project_id": project_id,
            "name": body.building_name or project_name,
            "address_or_reference": body.location,
            "use_type": None,
            "storeys": None,
            "year_built": None,
            "gross_floor_area_m2": None,
            "notes": None,
            "created_by": ctx.user_id,
        },
    )
    await record_audit(
        s,
        ctx,
        action="building.created",
        entity_type="building",
        entity_id=building_id,
        changes={"project_id": project_id, "name": body.building_name or project_name},
        request_id=rid,
    )

    survey_id = await places_repo.insert_survey(
        s,
        ctx.org_id,
        {
            "id": uuid.uuid7(),
            "building_id": building_id,
            "surveyor_user_id": None,
            "surveyor_name": None,
            "started_on": datetime.now(UTC).date(),
            "summary": None,
            "created_by": ctx.user_id,
        },
    )
    await record_audit(
        s,
        ctx,
        action="survey.created",
        entity_type="pre_demolition_survey",
        entity_id=survey_id,
        changes={"building_id": building_id, "status": "draft"},
        request_id=rid,
    )

    insp_row = await _insert_inspection(
        s,
        ctx,
        context="pre_demolition",
        survey_id=survey_id,
        load_id=None,
        body=body,
        rid=rid,
    )
    await places_repo.set_survey_status(s, ctx.org_id, survey_id, "in_progress")
    await _status_audit(
        s, ctx, "survey", "pre_demolition_survey", survey_id, "draft", "in_progress", rid
    )

    inspection = InspectionOut.model_validate(dict(insp_row))
    return GuidedInspectionOut(
        inspection_id=inspection.id,
        workflow_type=body.workflow_type,
        context="pre_demolition",
        site_id=site_id,
        project_id=project_id,
        building_id=building_id,
        survey_id=survey_id,
        load_id=None,
        weighbridge_id=None,
        inspection=inspection,
    )


async def _create_after_demolition(
    s: AsyncSession,
    ctx: TenantContext,
    body: GuidedInspectionCreate,
    *,
    site_id: uuid.UUID,
    project_id: uuid.UUID,
    site_address: str | None,
    rid: str | None,
) -> GuidedInspectionOut:
    load_id = uuid.uuid7()
    reference = body.load_reference or _default_load_ref()
    load_row = await loads_repo.insert_load(
        s,
        ctx.org_id,
        {
            "id": load_id,
            "site_id": site_id,
            "reference": reference,
            "received_at": None,
            "notes": None,
            "origin_kind": "own_project",
            "origin_project_id": project_id,
            "origin_org_name": None,
            "origin_site_address": site_address,
            "origin_contact": None,
            "origin_external_ref": None,
            "generator_registration_no": None,
            "transport_document_no": None,
            "vehicle_registration": body.vehicle_registration,
            "haulier": None,
            "declared_material": None,
            "declared_source_activity": "demolition",
            "origin_declared_by": None,
            "origin_recorded_by": ctx.user_id,
            "created_by": ctx.user_id,
        },
    )
    await record_audit(
        s,
        ctx,
        action="load.created",
        entity_type="incoming_load",
        entity_id=load_id,
        changes={
            "reference": load_row["reference"],
            "site_id": site_id,
            "origin_kind": "own_project",
            "origin_project_id": project_id,
        },
        request_id=rid,
    )

    weighbridge_id: uuid.UUID | None = None
    if body.weighbridge is not None:
        weighbridge_id = await insert_weighbridge_record(s, ctx, load_id, body.weighbridge, rid)

    insp_row = await _insert_inspection(
        s,
        ctx,
        context="incoming_load",
        survey_id=None,
        load_id=load_id,
        body=body,
        rid=rid,
    )
    await loads_repo.set_load_status(s, ctx.org_id, load_id, "inspecting")
    await _status_audit(s, ctx, "load", "incoming_load", load_id, "received", "inspecting", rid)

    inspection = InspectionOut.model_validate(dict(insp_row))
    return GuidedInspectionOut(
        inspection_id=inspection.id,
        workflow_type=body.workflow_type,
        context="incoming_load",
        site_id=site_id,
        project_id=project_id,
        building_id=None,
        survey_id=None,
        load_id=load_id,
        weighbridge_id=weighbridge_id,
        inspection=inspection,
    )


async def _insert_inspection(
    s: AsyncSession,
    ctx: TenantContext,
    *,
    context: str,
    survey_id: uuid.UUID | None,
    load_id: uuid.UUID | None,
    body: GuidedInspectionCreate,
    rid: str | None,
) -> RowMapping:
    values: dict[str, Any] = {
        "id": uuid.uuid7(),
        "context": context,
        "survey_id": survey_id,
        "load_id": load_id,
        "level": body.level,
        "zone_or_room": body.zone_or_room,
        "location_note": body.location_note,
        "created_by": ctx.user_id,
    }
    row = await inspections_repo.insert_inspection(s, ctx.org_id, values)
    await record_audit(
        s,
        ctx,
        action="inspection.created",
        entity_type="inspection",
        entity_id=row["id"],
        changes={"context": context, "survey_id": survey_id, "load_id": load_id},
        request_id=rid,
    )
    return row
