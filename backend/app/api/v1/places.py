"""Sites, projects, buildings and pre-demolition surveys: /api/v1/orgs/{org_id}/…

Routers are thin: each declares its permission (checked by ``require``,
then again in the service), parses input and calls one service method.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import Db, RequestId, require
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.places.schemas import (
    BuildingCreate,
    BuildingOut,
    ProjectCreate,
    ProjectOut,
    ProjectStatus,
    ProjectStatusUpdate,
    SiteCreate,
    SiteKind,
    SiteOut,
    SurveyCreate,
    SurveyOut,
    SurveyStatusUpdate,
)
from app.modules.places.service import PlacesService

router = APIRouter(prefix="/orgs/{org_id}", tags=["sites and projects"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanWriteSites = Annotated[TenantContext, Depends(require(Permission.SITE_WRITE))]
CanWriteProjects = Annotated[TenantContext, Depends(require(Permission.PROJECT_WRITE))]


def places(db: Db) -> PlacesService:
    return PlacesService(db)


Places = Annotated[PlacesService, Depends(places)]


@router.post("/sites", status_code=status.HTTP_201_CREATED, summary="Create a site")
async def create_site(body: SiteCreate, ctx: CanWriteSites, svc: Places, rid: RequestId) -> SiteOut:
    return await svc.create_site(ctx, body, rid)


@router.get("/sites", summary="List sites")
async def list_sites(
    ctx: CanRead,
    svc: Places,
    kind: SiteKind | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[SiteOut]:
    return await svc.list_sites(ctx, kind=kind, cursor=decode_cursor(cursor), limit=limit)


@router.get("/sites/{site_id}", summary="Get a site")
async def get_site(site_id: uuid.UUID, ctx: CanRead, svc: Places) -> SiteOut:
    return await svc.get_site(ctx, site_id)


@router.post("/projects", status_code=status.HTTP_201_CREATED, summary="Create a project")
async def create_project(
    body: ProjectCreate, ctx: CanWriteProjects, svc: Places, rid: RequestId
) -> ProjectOut:
    return await svc.create_project(ctx, body, rid)


@router.get("/projects", summary="List projects")
async def list_projects(
    ctx: CanRead,
    svc: Places,
    site_id: uuid.UUID | None = None,
    status: ProjectStatus | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[ProjectOut]:
    return await svc.list_projects(
        ctx, site_id=site_id, status=status, cursor=decode_cursor(cursor), limit=limit
    )


@router.get("/projects/{project_id}", summary="Get a project")
async def get_project(project_id: uuid.UUID, ctx: CanRead, svc: Places) -> ProjectOut:
    return await svc.get_project(ctx, project_id)


@router.patch("/projects/{project_id}", summary="Change a project's status")
async def change_project_status(
    project_id: uuid.UUID,
    body: ProjectStatusUpdate,
    ctx: CanWriteProjects,
    svc: Places,
    rid: RequestId,
) -> ProjectOut:
    return await svc.change_project_status(ctx, project_id, body, rid)


@router.post(
    "/projects/{project_id}/buildings",
    status_code=status.HTTP_201_CREATED,
    summary="Add a building to a project",
)
async def create_building(
    project_id: uuid.UUID,
    body: BuildingCreate,
    ctx: CanWriteProjects,
    svc: Places,
    rid: RequestId,
) -> BuildingOut:
    return await svc.create_building(ctx, project_id, body, rid)


@router.get("/projects/{project_id}/buildings", summary="List a project's buildings")
async def list_buildings(
    project_id: uuid.UUID,
    ctx: CanRead,
    svc: Places,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[BuildingOut]:
    return await svc.list_buildings(ctx, project_id, decode_cursor(cursor), limit)


@router.get("/buildings/{building_id}", summary="Get a building")
async def get_building(building_id: uuid.UUID, ctx: CanRead, svc: Places) -> BuildingOut:
    return await svc.get_building(ctx, building_id)


@router.post(
    "/buildings/{building_id}/surveys",
    status_code=status.HTTP_201_CREATED,
    summary="Start a pre-demolition survey of a building",
)
async def create_survey(
    building_id: uuid.UUID,
    body: SurveyCreate,
    ctx: CanWriteProjects,
    svc: Places,
    rid: RequestId,
) -> SurveyOut:
    return await svc.create_survey(ctx, building_id, body, rid)


@router.get("/buildings/{building_id}/surveys", summary="List a building's surveys")
async def list_surveys(
    building_id: uuid.UUID,
    ctx: CanRead,
    svc: Places,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[SurveyOut]:
    return await svc.list_surveys(ctx, building_id, decode_cursor(cursor), limit)


@router.get("/surveys/{survey_id}", summary="Get a survey")
async def get_survey(survey_id: uuid.UUID, ctx: CanRead, svc: Places) -> SurveyOut:
    return await svc.get_survey(ctx, survey_id)


@router.patch("/surveys/{survey_id}", summary="Change a survey's status")
async def change_survey_status(
    survey_id: uuid.UUID,
    body: SurveyStatusUpdate,
    ctx: CanWriteProjects,
    svc: Places,
    rid: RequestId,
) -> SurveyOut:
    return await svc.change_survey_status(ctx, survey_id, body, rid)
