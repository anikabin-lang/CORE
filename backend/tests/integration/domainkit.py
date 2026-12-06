"""Seeding the Task 05 domain through the services, as an org_admin of ``org``."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from app.modules.identity.permissions import Role
from app.modules.inspections import repository as inspections_repo
from app.modules.inspections.schemas import InspectionCreate
from app.modules.inspections.service import InspectionsService
from app.modules.jobs import service as jobs
from app.modules.jobs.kinds import JobKind
from app.modules.loads.schemas import LoadCreate, WeighbridgeCreate
from app.modules.loads.service import LoadsService
from app.modules.media import repository as media_repo
from app.modules.media.policy import original_key
from app.modules.places import repository as places_repo
from app.modules.places.schemas import BuildingCreate, ProjectCreate, SiteCreate
from app.modules.places.service import PlacesService


@dataclass(frozen=True)
class Domain:
    """One of everything in one organisation."""

    org: uuid.UUID
    site: uuid.UUID
    facility: uuid.UUID
    project: uuid.UUID
    building: uuid.UUID
    survey: uuid.UUID
    survey_inspection: uuid.UUID
    load: uuid.UUID
    weighbridge: uuid.UUID
    load_inspection: uuid.UUID
    media: uuid.UUID
    document: uuid.UUID


def admin_ctx(org: uuid.UUID, user: uuid.UUID) -> TenantContext:
    return TenantContext(org, user, Role.ORG_ADMIN)


async def seed_domain(db: Database, org: uuid.UUID, admin: uuid.UUID) -> Domain:
    ctx = admin_ctx(org, admin)
    places, loads, inspections = PlacesService(db), LoadsService(db), InspectionsService(db)
    site = await places.create_site(
        ctx, SiteCreate(name="Tower site", kind="demolition_site"), None
    )
    facility = await places.create_site(
        ctx, SiteCreate(name="Recovery yard", kind="recovery_facility"), None
    )
    project = await places.create_project(
        ctx, ProjectCreate(site_id=site.id, name="Tower demolition"), None
    )
    building = await places.create_building(ctx, project.id, BuildingCreate(name="Block A"), None)
    # Seed historical pre-demolition records directly in SQL so historical read/RLS/inventory
    # tests can run while creation APIs remain rejected for the After-demolition MVP.
    async with tenant_session(db, ctx) as s:
        survey_id = await places_repo.insert_survey(
            s,
            org,
            {
                "id": uuid.uuid7(),
                "building_id": building.id,
                "surveyor_user_id": None,
                "surveyor_name": None,
                "started_on": None,
                "summary": None,
                "created_by": admin,
            },
        )
        survey_insp = await inspections_repo.insert_inspection(
            s,
            org,
            {
                "id": uuid.uuid7(),
                "context": "pre_demolition",
                "survey_id": survey_id,
                "load_id": None,
                "level": "Ground",
                "zone_or_room": None,
                "location_note": None,
                "created_by": admin,
            },
        )
        await places_repo.set_survey_status(s, org, survey_id, "in_progress")
    load = await loads.create_load(
        ctx,
        LoadCreate(
            site_id=facility.id,
            reference=f"T-{uuid.uuid4().hex[:10]}",
            weighbridge=WeighbridgeCreate(
                unit="kg", net=Decimal(8200), measured_at=datetime.now(UTC)
            ),
        ),
        None,
    )
    load_inspection = await inspections.create_for_load(ctx, load.id, InspectionCreate(), None)
    media = await seed_pending_media(db, ctx, inspection_id=load_inspection.id)
    document = await seed_pending_media(
        db, ctx, load_id=load.id, kind="document", content_type="application/pdf"
    )
    return Domain(
        org=org,
        site=site.id,
        facility=facility.id,
        project=project.id,
        building=building.id,
        survey=survey_id,
        survey_inspection=survey_insp["id"],
        load=load.id,
        weighbridge=load.weighbridge_records[0].id,
        load_inspection=load_inspection.id,
        media=media,
        document=document,
    )


async def seed_pending_media(
    db: Database,
    ctx: TenantContext,
    *,
    inspection_id: uuid.UUID | None = None,
    load_id: uuid.UUID | None = None,
    kind: str = "image",
    content_type: str = "image/jpeg",
) -> uuid.UUID:
    """A pending asset and its expiry job, as an upload intent creates them
    (without signing URLs, so no object storage is needed)."""
    media_id = uuid.uuid7()
    extension = {"image/jpeg": "jpg", "application/pdf": "pdf"}[content_type]
    async with tenant_session(db, ctx) as s:
        row = await media_repo.insert(
            s,
            ctx.org_id,
            {
                "id": media_id,
                "inspection_id": inspection_id,
                "load_id": load_id,
                "kind": kind,
                "storage_key": original_key(ctx.org_id, media_id, extension),
                "original_filename": None,
                "content_type": content_type,
                "byte_size": 1000,
                "captured_at": None,
                "uploaded_by": ctx.user_id,
                "window_s": 24 * 3600,
            },
        )
        await jobs.enqueue(
            s,
            ctx.org_id,
            JobKind.MEDIA_PENDING_EXPIRY,
            media_asset_id=media_id,
            max_attempts=3,
            available_at=row["upload_expires_at"],
        )
    return media_id
