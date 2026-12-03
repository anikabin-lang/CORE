"""API shapes for the component inventory (API_CONTRACTS.md, D-028).

Clients never send ownership, the survey of an existing item, a review id for a
prediction, or a category for a reviewed detection: the server derives them.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.modules.common import Strict

Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Millimetres = Annotated[Decimal, Field(gt=0, le=100000, max_digits=9, decimal_places=1)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]

Unit = Literal["each", "m", "m2"]
Condition = Literal["good", "fair", "poor", "damaged", "unknown"]
ReusePotential = Literal[
    "reusable", "reusable_after_repair", "recyclable_only", "not_recoverable", "undetermined"
]
DimensionBasis = Literal["measured", "estimated", "from_drawing", "ai_estimated"]
ItemStatus = Literal["draft", "confirmed", "withdrawn"]


class ItemDetails(Strict):
    """Descriptive fields a person fills in (all optional on create)."""

    subcategory: Code | None = None
    primary_material: Code | None = None
    description: Long | None = None
    quantity: Quantity = Decimal(1)
    unit: Unit = "each"
    level: Short | None = None
    zone_or_room: Short | None = None
    location_note: Note | None = None
    condition: Condition = "unknown"
    reuse_potential: ReusePotential = "undetermined"
    width_mm: Millimetres | None = None
    height_mm: Millimetres | None = None
    depth_mm: Millimetres | None = None
    dimension_basis: DimensionBasis | None = None

    @model_validator(mode="after")
    def _basis(self) -> ItemDetails:
        has_dimension = any(v is not None for v in (self.width_mm, self.height_mm, self.depth_mm))
        if has_dimension != (self.dimension_basis is not None):
            raise ValueError("dimensions and dimension_basis are given together")
        return self


class ItemCreate(ItemDetails):
    """Create a draft item from a reviewed detection, or manually.

    ``reviewed_detection``: give ``prediction_id`` (its current review must be
    accepted or corrected) or ``review_id`` (an *added* review). The category
    comes from that detection. ``manual``: give ``category``; the photographs
    are optional evidence. ``media_asset_ids`` adds photographs of the same
    component as supporting evidence.
    """

    source: Literal["reviewed_detection", "manual"]
    prediction_id: uuid.UUID | None = None
    review_id: uuid.UUID | None = None
    category: Code | None = None
    media_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _source(self) -> ItemCreate:
        if self.source == "reviewed_detection":
            if (self.prediction_id is None) == (self.review_id is None):
                raise ValueError("give exactly one of prediction_id and review_id")
            if self.category is not None:
                raise ValueError("the category comes from the reviewed detection")
        else:
            if self.prediction_id is not None or self.review_id is not None:
                raise ValueError("a manual item has no detection")
            if self.category is None:
                raise ValueError("a manual item needs a category")
        if len(set(self.media_asset_ids)) != len(self.media_asset_ids):
            raise ValueError("media_asset_ids repeats a photograph")
        return self


class ItemUpdate(Strict):
    """Only the fields that are sent change; ``null`` clears an optional one."""

    subcategory: Code | None = None
    primary_material: Code | None = None
    description: Long | None = None
    quantity: Quantity | None = None
    unit: Unit | None = None
    level: Short | None = None
    zone_or_room: Short | None = None
    location_note: Note | None = None
    condition: Condition | None = None
    reuse_potential: ReusePotential | None = None
    width_mm: Millimetres | None = None
    height_mm: Millimetres | None = None
    depth_mm: Millimetres | None = None
    dimension_basis: DimensionBasis | None = None

    @model_validator(mode="after")
    def _not_null(self) -> ItemUpdate:
        required = ("quantity", "unit", "condition", "reuse_potential")
        for name in required:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be cleared")
        if not self.model_fields_set:
            raise ValueError("nothing to change")
        return self


class EvidenceCreate(Strict):
    """Exactly one of: a reviewed prediction, an added review, or a plain photograph."""

    prediction_id: uuid.UUID | None = None
    review_id: uuid.UUID | None = None
    media_asset_id: uuid.UUID | None = None
    role: Literal["primary", "supporting"] = "supporting"

    @model_validator(mode="after")
    def _one(self) -> EvidenceCreate:
        given = [v for v in (self.prediction_id, self.review_id, self.media_asset_id) if v]
        if len(given) != 1:
            raise ValueError("give exactly one of prediction_id, review_id and media_asset_id")
        return self


class WithdrawRequest(Strict):
    reason: Note


class EvidenceOut(BaseModel):
    id: uuid.UUID
    media_asset_id: uuid.UUID
    prediction_id: uuid.UUID | None
    human_review_id: uuid.UUID | None
    role: Literal["primary", "supporting"]
    created_by: uuid.UUID
    created_at: datetime


class ItemOut(BaseModel):
    id: uuid.UUID
    survey_id: uuid.UUID
    status: ItemStatus
    category: str
    category_basis: Literal["ai_reviewed", "manual"]
    taxonomy_id: str  # provenance of the category (a labelled MOCK taxonomy for now)
    taxonomy_version: str
    subcategory: str | None
    primary_material: str | None
    description: str | None
    quantity: Decimal
    unit: Unit
    level: str | None
    zone_or_room: str | None
    location_note: str | None
    condition: Condition
    reuse_potential: ReusePotential
    width_mm: Decimal | None
    height_mm: Decimal | None
    depth_mm: Decimal | None
    dimension_basis: DimensionBasis | None
    evidence_count: int
    evidence: list[EvidenceOut] | None = None  # in single-item responses
    created_by: uuid.UUID
    confirmed_by: uuid.UUID | None
    confirmed_at: datetime | None
    withdrawn_at: datetime | None
    withdraw_reason: str | None
    created_at: datetime
    updated_at: datetime
