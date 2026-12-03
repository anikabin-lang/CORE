"""Business rules for sites, projects, buildings and surveys.

Every method checks its permission (``authorize``), runs in one tenant
transaction, and writes an audit event for each create and status change.
Parent rows are locked before a child is added or a status changes, so the
"which states accept children" rules cannot race (DATA_FLOW.md §4.6).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import RowMapping

from app.core.audit import record_audit
from app.core.db import Database
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, page
from app.core.tenancy import TenantContext, tenant_session
from app.modules import lifecycle
from app.modules.common import unknown_reference
from app.modules.identity.permissions import Permission, authorize
from app.modules.inventory import service as inventory
from app.modules.places import repository as repo
from app.modules.places.schemas import (
    BuildingCreate,
    BuildingOut,
    ProjectCreate,
    ProjectOut,
    ProjectStatusUpdate,
    SiteCreate,
    SiteOut,
    SurveyCreate,
    SurveyOut,
    SurveyStatusUpdate,
)


def _site(row: RowMapping) -> SiteOut:
    return SiteOut.model_validate(dict(row))


def _project(row: RowMapping) -> ProjectOut:
    return ProjectOut.model_validate(dict(row))


def _building(row: RowMapping) -> BuildingOut:
    return BuildingOut.model_validate(dict(row))


def _survey(row: RowMapping) -> SurveyOut:
    return SurveyOut.model_validate(dict(row))


def _id(row: RowMapping) -> uuid.UUID:
    value: uuid.UUID = row["id"]
    return value


class PlacesService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ sites

    async def create_site(self, ctx: TenantContext, body: SiteCreate, rid: str | None) -> SiteOut:
        authorize(ctx, Permission.SITE_WRITE)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.insert_site(
                s, ctx.org_id, {"id": uuid.uuid7(), "created_by": ctx.user_id, **body.model_dump()}
            )
            await record_audit(
                s,
                ctx,
                action="site.created",
                entity_type="site",
                entity_id=row["id"],
                changes={"name": row["name"], "kind": row["kind"]},
                request_id=rid,
            )
        return _site(row)

    async def get_site(self, ctx: TenantContext, site_id: uuid.UUID) -> SiteOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_site(s, ctx.org_id, site_id)
        if row is None:
            raise NotFound("Site not found.")
        return _site(row)

    async def list_sites(
        self, ctx: TenantContext, *, kind: str | None, cursor: uuid.UUID | None, limit: int
    ) -> Page[SiteOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            rows = await repo.list_sites(s, ctx.org_id, kind=kind, cursor=cursor, limit=limit)
        return page(rows, limit, _site, _id)

    # --------------------------------------------------------------- projects

    async def create_project(
        self, ctx: TenantContext, body: ProjectCreate, rid: str | None
    ) -> ProjectOut:
        authorize(ctx, Permission.PROJECT_WRITE)
        async with tenant_session(self.db, ctx) as s:
            site = await repo.get_site(s, ctx.org_id, body.site_id, lock=True)
            if site is None:
                raise unknown_reference("site_id", "site")
            if site["archived_at"] is not None:
                raise Conflict("The site is archived.")
            row = await repo.insert_project(
                s, ctx.org_id, {"id": uuid.uuid7(), "created_by": ctx.user_id, **body.model_dump()}
            )
            await record_audit(
                s,
                ctx,
                action="project.created",
                entity_type="project",
                entity_id=row["id"],
                changes={"site_id": row["site_id"], "name": row["name"], "status": row["status"]},
                request_id=rid,
            )
        return _project(row)

    async def get_project(self, ctx: TenantContext, project_id: uuid.UUID) -> ProjectOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_project(s, ctx.org_id, project_id)
        if row is None:
            raise NotFound("Project not found.")
        return _project(row)

    async def list_projects(
        self,
        ctx: TenantContext,
        *,
        site_id: uuid.UUID | None,
        status: str | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[ProjectOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            rows = await repo.list_projects(
                s, ctx.org_id, site_id=site_id, status=status, cursor=cursor, limit=limit
            )
        return page(rows, limit, _project, _id)

    async def change_project_status(
        self,
        ctx: TenantContext,
        project_id: uuid.UUID,
        body: ProjectStatusUpdate,
        rid: str | None,
    ) -> ProjectOut:
        authorize(ctx, Permission.PROJECT_WRITE)
        async with tenant_session(self.db, ctx) as s:
            current = await repo.get_project(s, ctx.org_id, project_id, lock=True)
            if current is None:
                raise NotFound("Project not found.")
            lifecycle.check_move(lifecycle.PROJECT, "project", current["status"], body.status)
            row = await repo.set_project_status(s, ctx.org_id, project_id, body.status)
            await record_audit(
                s,
                ctx,
                action="project.status_changed",
                entity_type="project",
                entity_id=project_id,
                changes={"status_from": current["status"], "status_to": body.status},
                request_id=rid,
            )
        return _project(row)

    # -------------------------------------------------------------- buildings

    async def create_building(
        self, ctx: TenantContext, project_id: uuid.UUID, body: BuildingCreate, rid: str | None
    ) -> BuildingOut:
        authorize(ctx, Permission.PROJECT_WRITE)
        async with tenant_session(self.db, ctx) as s:
            project = await repo.get_project(s, ctx.org_id, project_id, lock=True)
            if project is None:
                raise NotFound("Project not found.")
            if project["status"] not in lifecycle.PROJECT_ACCEPTS_CHILDREN:
                raise Conflict(f"A {project['status']} project accepts no new buildings.")
            building_id = await repo.insert_building(
                s,
                ctx.org_id,
                {
                    "id": uuid.uuid7(),
                    "project_id": project_id,
                    "created_by": ctx.user_id,
                    **body.model_dump(),
                },
            )
            await record_audit(
                s,
                ctx,
                action="building.created",
                entity_type="building",
                entity_id=building_id,
                changes={"project_id": project_id, "name": body.name},
                request_id=rid,
            )
            row = await repo.get_building(s, ctx.org_id, building_id)
        assert row is not None
        return _building(row)

    async def get_building(self, ctx: TenantContext, building_id: uuid.UUID) -> BuildingOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_building(s, ctx.org_id, building_id)
        if row is None:
            raise NotFound("Building not found.")
        return _building(row)

    async def list_buildings(
        self, ctx: TenantContext, project_id: uuid.UUID, cursor: uuid.UUID | None, limit: int
    ) -> Page[BuildingOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            if await repo.get_project(s, ctx.org_id, project_id) is None:
                raise NotFound("Project not found.")
            rows = await repo.list_buildings(s, ctx.org_id, project_id, cursor, limit)
        return page(rows, limit, _building, _id)

    # ---------------------------------------------------------------- surveys

    async def create_survey(
        self, ctx: TenantContext, building_id: uuid.UUID, body: SurveyCreate, rid: str | None
    ) -> SurveyOut:
        authorize(ctx, Permission.PROJECT_WRITE)
        async with tenant_session(self.db, ctx) as s:
            parent = await repo.building_project_for_update(s, ctx.org_id, building_id)
            if parent is None:
                raise NotFound("Building not found.")
            if parent["project_status"] not in lifecycle.PROJECT_ACCEPTS_CHILDREN:
                raise Conflict(f"A {parent['project_status']} project accepts no new surveys.")
            if body.surveyor_user_id is not None and not await repo.is_active_member(
                s, ctx.org_id, body.surveyor_user_id
            ):
                raise unknown_reference("surveyor_user_id", "member")
            survey_id = await repo.insert_survey(
                s,
                ctx.org_id,
                {
                    "id": uuid.uuid7(),
                    "building_id": building_id,
                    "created_by": ctx.user_id,
                    **body.model_dump(),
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
            row = await repo.get_survey(s, ctx.org_id, survey_id)
        assert row is not None
        return _survey(row)

    async def get_survey(self, ctx: TenantContext, survey_id: uuid.UUID) -> SurveyOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_survey(s, ctx.org_id, survey_id)
        if row is None:
            raise NotFound("Survey not found.")
        return _survey(row)

    async def list_surveys(
        self, ctx: TenantContext, building_id: uuid.UUID, cursor: uuid.UUID | None, limit: int
    ) -> Page[SurveyOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            if await repo.get_building(s, ctx.org_id, building_id) is None:
                raise NotFound("Building not found.")
            rows = await repo.list_surveys(s, ctx.org_id, building_id, cursor, limit)
        return page(rows, limit, _survey, _id)

    async def change_survey_status(
        self,
        ctx: TenantContext,
        survey_id: uuid.UUID,
        body: SurveyStatusUpdate,
        rid: str | None,
    ) -> SurveyOut:
        """``draft -> in_progress -> completed``. Completing records the date.

        Completing needs no draft inventory item (D-028). Whether every inspection of
        the survey must be closed first is undecided and not enforced (D-028).
        """
        authorize(ctx, Permission.PROJECT_WRITE)
        async with tenant_session(self.db, ctx) as s:
            current = await repo.get_survey(s, ctx.org_id, survey_id, lock=True)
            if current is None:
                raise NotFound("Survey not found.")
            lifecycle.check_move(lifecycle.SURVEY, "survey", current["status"], body.status)
            completed_on = None
            if body.status == "completed":
                completed_on = body.completed_on or datetime.now(UTC).date()
                # The survey row is locked FOR UPDATE, and every inventory write takes
                # it FOR SHARE, so no draft can appear after this check (and a
                # database trigger refuses completion with drafts regardless).
                drafts = await inventory.count_drafts(s, ctx.org_id, survey_id)
                if drafts:
                    raise inventory.SurveyHasDraftInventory(
                        f"The survey still has {drafts} draft inventory item(s): confirm or "
                        "withdraw them first.",
                        errors=[{"field": "status", "message": f"{drafts} draft item(s)"}],
                    )
                started = current["started_on"]
                if started is not None and completed_on < started:
                    raise ValidationFailed(
                        "completed_on is before started_on.",
                        errors=[{"field": "completed_on", "message": "before started_on"}],
                    )
            await repo.set_survey_status(s, ctx.org_id, survey_id, body.status, completed_on)
            await record_audit(
                s,
                ctx,
                action="survey.status_changed",
                entity_type="pre_demolition_survey",
                entity_id=survey_id,
                changes={"status_from": current["status"], "status_to": body.status},
                request_id=rid,
            )
            row = await repo.get_survey(s, ctx.org_id, survey_id)
        assert row is not None
        return _survey(row)
