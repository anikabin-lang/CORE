"""API shapes for model runs and predictions (API_CONTRACTS.md §3.2-3.4, D-027).

Clients never see chunks, jobs, object keys or the inference service. Every
run and prediction carries ``source`` (``mock`` until a real adapter exists);
the UI must show a MOCK DATA badge for ``source == "mock"``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.common import Strict
from app.modules.inference.contract import TaskName

RunStatus = Literal["queued", "running", "succeeded", "partially_succeeded", "failed", "cancelled"]
InputStatus = Literal["pending", "succeeded", "failed", "cancelled"]
PredictionType = Literal["instance", "region", "composition"]
ReviewStatus = Literal["unreviewed", "accepted", "corrected", "uncertain", "rejected"]


class ModelRunCreate(Strict):
    inspection_id: uuid.UUID
    # Default: every uploaded image of the inspection whose rendition is ready.
    media_asset_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=1000)
    # Default: every task of the inspection's context.
    tasks: list[TaskName] | None = Field(default=None, min_length=1, max_length=3)

    @model_validator(mode="after")
    def _no_repeats(self) -> ModelRunCreate:
        if self.media_asset_ids is not None and len(set(self.media_asset_ids)) != len(
            self.media_asset_ids
        ):
            raise ValueError("media_asset_ids repeats a media asset")
        if self.tasks is not None and len(set(self.tasks)) != len(self.tasks):
            raise ValueError("tasks repeats a task")
        return self


class Progress(BaseModel):
    succeeded: int
    failed: int
    cancelled: int
    pending: int
    total: int


class ModelProvenance(BaseModel):
    name: str
    version: str
    taxonomy_id: str
    taxonomy_version: str
    contract_version: str


class RunError(BaseModel):
    code: str


class ModelRunOut(BaseModel):
    id: uuid.UUID
    inspection_id: uuid.UUID
    context: str
    status: RunStatus
    tasks: list[str]
    source: Literal["mock", "live"]
    adapter: Literal["mock", "http"]
    progress: Progress
    model: ModelProvenance
    error: RunError | None
    cancel_requested_at: datetime | None
    retry_of_model_run_id: uuid.UUID | None
    requested_by: uuid.UUID | None
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RenditionOut(BaseModel):
    sha256: str
    width: int
    height: int
    preprocessing_version: str


class ModelRunInputOut(BaseModel):
    id: uuid.UUID
    media_asset_id: uuid.UUID
    status: InputStatus
    error_code: str | None
    error_retryable: bool | None
    prediction_count: int
    rendition: RenditionOut  # exactly what was sent
    finished_at: datetime | None


class MaskOut(BaseModel):
    format: Literal["png"]
    width: int
    height: int
    pixel_count: int | None = None
    extent: dict[str, float] | None = None
    url: str | None  # short-lived signed GET (null without object storage)


class ReviewSummary(BaseModel):
    id: uuid.UUID
    decision: str
    corrected_label: str | None
    corrected_payload: dict[str, Any] | None
    reviewer_id: uuid.UUID
    created_at: datetime


class TaxonomyOut(BaseModel):
    id: str
    version: str


class ModelOut(BaseModel):
    name: str
    version: str


class PredictionOut(BaseModel):
    """Coordinates are normalised (0-1) in the upright rendition the model saw."""

    id: uuid.UUID
    model_run_id: uuid.UUID
    media_asset_id: uuid.UUID
    type: PredictionType
    label: str | None  # null for composition
    confidence: float | None
    bbox: dict[str, float] | None = None  # instance
    area_fraction: float | None = None  # region
    polygons: list[list[list[float]]] | None = None  # region
    mask: MaskOut | None = None  # region, or instance with a mask
    composition: dict[str, Any] | None = None  # {basis, components}
    taxonomy: TaxonomyOut
    model: ModelOut
    contract_version: str
    source: Literal["mock", "live"]
    created_at: datetime
    review_status: ReviewStatus  # from the latest review
    current_review: ReviewSummary | None
