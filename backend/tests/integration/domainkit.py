"""Seeding the Task 05 domain through the services, as an org_admin of ``org``."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from app.core.db import Database
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Role
from app.modules.inspections.schemas import InspectionCreate
from app.modules.inspections.service import InspectionsService, MediaRegistration
from app.modules.loads.schemas import LoadCreate, WeighbridgeCreate
from app.modules.loads.service import LoadsService
from app.modules.places.schemas import BuildingCreate, ProjectCreate, SiteCreate, SurveyCreate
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
    survey = await places.create_survey(ctx, building.id, SurveyCreate(), None)
    survey_inspection = await inspections.create_for_survey(
        ctx, survey.id, InspectionCreate(level="Ground"), None
    )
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
    media = await inspections.register_media(
        ctx,
        MediaRegistration(kind="image", content_type="image/jpeg", byte_size=1000),
        inspection_id=load_inspection.id,
    )
    document = await inspections.register_media(
        ctx,
        MediaRegistration(kind="document", content_type="application/pdf", byte_size=1000),
        load_id=load.id,
    )
    return Domain(
        org=org,
        site=site.id,
        facility=facility.id,
        project=project.id,
        building=building.id,
        survey=survey.id,
        survey_inspection=survey_inspection.id,
        load=load.id,
        weighbridge=load.weighbridge_records[0].id,
        load_inspection=load_inspection.id,
        media=media.id,
        document=document.id,
    )
