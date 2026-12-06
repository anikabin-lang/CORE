"""API shapes for human reviews (API_CONTRACTS.md §3.5, D-027).

Geometry uses the predictions' convention: normalised 0-1 coordinates in the
upright rendition (origin top-left). A correction is stored in the same
normalised shape as the prediction it corrects.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.modules.common import Strict

Label = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")]
Unit = Annotated[float, Field(ge=0, le=1)]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Decision = Literal["accepted", "corrected", "uncertain", "rejected", "added"]


class BoxIn(Strict):
    x: Unit
    y: Unit
    w: Unit
    h: Unit

    @model_validator(mode="after")
    def _inside(self) -> BoxIn:
        if self.x + self.w > 1 + 1e-6 or self.y + self.h > 1 + 1e-6 or not (self.w and self.h):
            raise ValueError("the box must have an area and lie inside the image")
        return self


Polygon = Annotated[list[tuple[Unit, Unit]], Field(min_length=3, max_length=1000)]


class ComponentIn(Strict):
    label: Label
    fraction: Unit


class GeometryIn(Strict):
    """Exactly one of: ``bbox`` (instance), ``polygons`` (region) or
    ``components`` (composition)."""

    bbox: BoxIn | None = None
    polygons: list[Polygon] | None = Field(default=None, min_length=1, max_length=50)
    components: list[ComponentIn] | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="after")
    def _exactly_one(self) -> GeometryIn:
        given = [v for v in (self.bbox, self.polygons, self.components) if v is not None]
        if len(given) != 1:
            raise ValueError("give exactly one of bbox, polygons and components")
        if self.components is not None and sum(c.fraction for c in self.components) > 1 + 1e-3:
            raise ValueError("fractions add up to more than 1")
        return self

    def payload(self) -> dict[str, Any]:
        if self.bbox is not None:
            return {"bbox": self.bbox.model_dump()}
        if self.polygons is not None:
            return {"polygons": [[list(p) for p in polygon] for polygon in self.polygons]}
        assert self.components is not None
        return {"components": [c.model_dump() for c in self.components]}


class PredictionReviewCreate(Strict):
    decision: Literal["accepted", "corrected", "uncertain", "rejected"]
    corrected_label: Label | None = None
    corrected_geometry: GeometryIn | None = None
    comment: Comment | None = None

    @model_validator(mode="after")
    def _correction(self) -> PredictionReviewCreate:
        changes = self.corrected_label is not None or self.corrected_geometry is not None
        if self.decision == "corrected" and not changes:
            raise ValueError("a correction needs corrected_label or corrected_geometry")
        if self.decision != "corrected" and changes:
            raise ValueError("only a correction carries a label or geometry")
        return self


class AddedDetectionCreate(Strict):
    """A missed object or region, drawn by the reviewer on a media asset."""

    type: Literal["instance", "region"]
    label: Label
    geometry: GeometryIn
    comment: Comment | None = None

    @model_validator(mode="after")
    def _geometry_matches_type(self) -> AddedDetectionCreate:
        if self.type == "instance" and self.geometry.bbox is None:
            raise ValueError("an added instance needs a bbox")
        if self.type == "region" and self.geometry.polygons is None:
            raise ValueError("an added region needs polygons")
        return self


class ReviewOut(BaseModel):
    id: uuid.UUID
    prediction_id: uuid.UUID | None  # null for an added detection
    media_asset_id: uuid.UUID
    decision: Decision
    type: str | None  # added detections only
    taxonomy_id: str | None
    taxonomy_version: str | None
    corrected_label: str | None
    corrected_payload: dict[str, Any] | None
    comment: str | None
    reviewer_id: uuid.UUID
    created_at: datetime
