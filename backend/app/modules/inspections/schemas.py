"""API shapes for inspections and media metadata.

Media rows carry metadata only in Task 05. Object keys, GPS and upload URLs
are not exposed; download and thumbnail URLs arrive with the upload flow
(Task 07).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.modules.common import LongText, Name, ShortText, Strict

InspectionContext = Literal["pre_demolition", "incoming_load"]
InspectionStatus = Literal["open", "completed", "void"]
MediaKind = Literal["image", "video", "document"]
MediaStatus = Literal["pending", "uploaded", "rejected", "deleted"]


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


class MediaOut(BaseModel):
    id: uuid.UUID
    inspection_id: uuid.UUID | None
    load_id: uuid.UUID | None
    kind: MediaKind
    original_filename: str | None
    content_type: str
    byte_size: int
    status: MediaStatus
    width: int | None
    height: int | None
    duration_ms: int | None
    captured_at: datetime | None
    uploaded_by: uuid.UUID | None
    created_at: datetime
