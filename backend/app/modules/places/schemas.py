"""API shapes for sites, projects, buildings and surveys."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.common import LongText, Name, Notes, ShortText, Strict

SiteKind = Literal["demolition_site", "recovery_facility", "other"]
ProjectStatus = Literal["planned", "active", "completed", "archived"]
UseType = Literal["residential", "commercial", "industrial", "institutional", "mixed", "other"]
SurveyStatus = Literal["draft", "in_progress", "completed"]

Latitude = Annotated[Decimal, Field(ge=-90, le=90, max_digits=9, decimal_places=6)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180, max_digits=9, decimal_places=6)]


class SiteCreate(Strict):
    name: Name
    kind: SiteKind
    address: LongText | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None

    @model_validator(mode="after")
    def _coordinates_pair(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude are given together")
        return self


class SiteOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: SiteKind
    address: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    created_at: datetime
    archived_at: datetime | None


class ProjectCreate(Strict):
    site_id: uuid.UUID
    name: Name
    reference: ShortText | None = None
    start_date: date | None = None
    end_date: date | None = None
    description: Notes | None = None

    @model_validator(mode="after")
    def _dates_ordered(self) -> Self:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        return self


class ProjectOut(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    name: str
    reference: str | None
    status: ProjectStatus
    start_date: date | None
    end_date: date | None
    description: str | None
    created_at: datetime
    updated_at: datetime


class ProjectStatusUpdate(Strict):
    status: ProjectStatus


class BuildingCreate(Strict):
    name: Name
    address_or_reference: LongText | None = None
    use_type: UseType | None = None
    storeys: Annotated[int, Field(ge=0, le=300)] | None = None
    year_built: Annotated[int, Field(ge=1000, le=2100)] | None = None
    gross_floor_area_m2: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)] | None = (
        None
    )
    notes: Notes | None = None


class BuildingOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    site_id: uuid.UUID
    name: str
    address_or_reference: str | None
    use_type: UseType | None
    storeys: int | None
    year_built: int | None
    gross_floor_area_m2: Decimal | None
    notes: str | None
    created_at: datetime
    archived_at: datetime | None


class SurveyCreate(Strict):
    surveyor_user_id: uuid.UUID | None = None
    surveyor_name: Name | None = None
    started_on: date | None = None
    summary: Notes | None = None


class SurveyOut(BaseModel):
    id: uuid.UUID
    building_id: uuid.UUID
    project_id: uuid.UUID
    site_id: uuid.UUID
    status: SurveyStatus
    surveyor_user_id: uuid.UUID | None
    surveyor_name: str | None
    started_on: date | None
    completed_on: date | None
    summary: str | None
    created_at: datetime
    updated_at: datetime


class SurveyStatusUpdate(Strict):
    status: SurveyStatus
    completed_on: date | None = None  # defaults to today when completing
