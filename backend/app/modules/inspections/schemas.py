"""API shapes for inspections (media shapes: app.modules.media.schemas)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.modules.common import LongText, Name, ShortText, Strict

InspectionContext = Literal["pre_demolition", "incoming_load"]
InspectionStatus = Literal["open", "completed", "void"]


class InspectionCreate(Strict):
    level: ShortText | None = None
    zone_or_room: Name | None = None
    location_note: LongText | None = None


class InspectionOut(BaseModel):
    id: uuid.UUID
    context: InspectionContext
    survey_id: uuid.UUID | None
    load_id: uuid.UUID | None
    level: str | None
    zone_or_room: str | None
    location_note: str | None
    status: InspectionStatus
    completed_at: datetime | None
    voided_at: datetime | None
    void_reason: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class InspectionStatusUpdate(Strict):
    status: Literal["completed", "void"]
    void_reason: LongText | None = None  # required for void
