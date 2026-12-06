"""API shapes for media (API_CONTRACTS.md §3.1, D-026).

Object keys, the bucket name and multipart upload ids are never response
fields; they appear only inside the short-lived signed URLs (path-style
addressing), which are signed for the browser-facing endpoint. GPS is never
returned.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.modules.common import Strict
from app.modules.media.policy import MediaKind

MediaStatus = Literal["pending", "uploaded", "rejected", "expired", "cancelled", "deleted"]
ProcessingStatus = Literal["queued", "succeeded", "failed", "not_applicable"]

ContentType = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=100, pattern=r"^[A-Za-z]+/[A-Za-z0-9.+-]+$"
    ),
]
Filename = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Sha256Hex = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[0-9a-fA-F]{64}$")
]


class UploadFile(Strict):
    filename: Filename | None = None  # kept as metadata only, never in a key or a log
    content_type: ContentType
    byte_size: int = Field(gt=0)
    kind: MediaKind | None = None  # default: from the content type (documents for a load)
    captured_at: datetime | None = None


class UploadIntentCreate(Strict):
    inspection_id: uuid.UUID | None = None
    load_id: uuid.UUID | None = None  # documents only (D-024)
    files: list[UploadFile] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_owner(self) -> UploadIntentCreate:
        if (self.inspection_id is None) == (self.load_id is None):
            raise ValueError("give exactly one of inspection_id and load_id")
        return self


class UploadPart(BaseModel):
    part_number: int
    byte_size: int
    upload_url: str


class UploadInstructions(BaseModel):
    """How to upload one file. ``method`` is null once the asset is no longer
    pending (already uploaded, expired, cancelled) or its window has closed."""

    media_asset_id: uuid.UUID
    status: MediaStatus
    method: Literal["PUT", "multipart"] | None
    # PUT: send exactly these headers and exactly byte_size bytes. A 412 means
    # the object is already stored: call complete.
    upload_url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    # multipart: PUT each part to its URL (exact sizes), then call complete.
    part_size: int | None = None
    parts: list[UploadPart] | None = None
    expires_at: datetime | None = None  # these URLs
    upload_expires_at: datetime | None  # the upload window (repeat the request for new URLs)


class UploadIntentOut(BaseModel):
    items: list[UploadInstructions]


class MediaComplete(Strict):
    sha256: Sha256Hex  # of the whole file, as the client computed it


class MediaOut(BaseModel):
    id: uuid.UUID
    inspection_id: uuid.UUID | None
    load_id: uuid.UUID | None
    kind: MediaKind
    original_filename: str | None
    content_type: str
    byte_size: int
    status: MediaStatus
    sha256: str | None  # hex, once verified
    rejection_code: str | None
    upload_expires_at: datetime | None
    verified_at: datetime | None
    width: int | None  # upright original, images
    height: int | None
    duration_ms: int | None
    parent_media_id: uuid.UUID | None = None
    frame_index: int | None = None
    frame_timestamp_ms: int | None = None
    frame_count: int = 0
    captured_at: datetime | None
    processing_status: ProcessingStatus | None
    processing_error_code: str | None
    preview_width: int | None
    preview_height: int | None
    thumbnail_width: int | None
    thumbnail_height: int | None
    # Short-lived signed GET URLs (uploaded assets only).
    download_url: str | None = None
    preview_url: str | None = None
    thumbnail_url: str | None = None
    uploaded_by: uuid.UUID | None
    created_at: datetime
