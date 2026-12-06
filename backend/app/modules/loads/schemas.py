"""API shapes for incoming loads, their declared origin and weighbridge records.

Weights are decimals in kilograms and serialise as JSON **strings**
(``"8200.000"``) so no precision is lost in transit (D-024). A ticket in
tonnes is converted to kilograms on input, and the entered unit is kept.
Origin values are always ``declared``; weighbridge values are ``measured``
(D-019). Nothing estimated from images is ever reported as a weight.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.common import LongText, MediumText, Notes, ShortText, Strict

LoadStatus = Literal["received", "inspecting", "reviewed", "accepted", "rejected"]
OriginKind = Literal["own_project", "external", "unknown"]
SourceActivity = Literal["demolition", "construction", "renovation", "unknown"]
WeightUnit = Literal["kg", "t"]

MAX_KG = Decimal("999999999.999")  # numeric(12,3)
KG_PER_TONNE = Decimal(1000)

# Up to 6 decimals in tonnes (gram precision); 3 in kilograms.
Weight = Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=6)]


class OriginIn(Strict):
    kind: OriginKind = "unknown"
    project_id: uuid.UUID | None = None  # own_project only: a project of this organisation
    org_name: MediumText | None = None
    site_address: LongText | None = None
    contact: MediumText | None = None
    external_ref: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    generator_registration_no: ShortText | None = None
    transport_document_no: ShortText | None = None
    vehicle_registration: Annotated[str, Field(min_length=1, max_length=50)] | None = None
    haulier: MediumText | None = None
    declared_material: MediumText | None = None
    declared_source_activity: SourceActivity = "unknown"
    declared_by: MediumText | None = None

    @model_validator(mode="after")
    def _project_iff_own(self) -> Self:
        if (self.kind == "own_project") != (self.project_id is not None):
            raise ValueError("project_id is given exactly when kind is own_project")
        return self


class OriginOut(BaseModel):
    value_basis: Literal["declared"] = "declared"
    kind: OriginKind
    project_id: uuid.UUID | None
    org_name: str | None
    site_address: str | None
    contact: str | None
    external_ref: str | None
    generator_registration_no: str | None
    transport_document_no: str | None
    vehicle_registration: str | None
    haulier: str | None
    declared_material: str | None
    declared_source_activity: SourceActivity
    declared_by: str | None
    recorded_by: uuid.UUID | None
    recorded_at: datetime | None


class WeighbridgeCreate(Strict):
    """A ticket: net only, or gross and tare (net is then computed or checked)."""

    unit: WeightUnit
    gross: Weight | None = None
    tare: Weight | None = None
    net: Weight | None = None
    measured_at: datetime
    ticket_reference: ShortText | None = None
    supersedes_id: uuid.UUID | None = None
    correction_reason: LongText | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        self._check_weights_given()
        self._check_correction_and_time()
        self._check_weight_limits()
        self.kilograms()  # net must come out positive
        return self

    def _check_weights_given(self) -> None:
        if (self.gross is None) != (self.tare is None):
            raise ValueError("gross and tare are given together")
        if self.gross is None and self.net is None:
            raise ValueError("give net, or gross and tare")
        if self.gross is not None and self.tare is not None:
            if self.tare >= self.gross:
                raise ValueError("tare must be below gross")
            if self.net is not None and self.net != self.gross - self.tare:
                raise ValueError("net must equal gross - tare")

    def _check_correction_and_time(self) -> None:
        if (self.supersedes_id is None) != (self.correction_reason is None):
            raise ValueError("a correction needs supersedes_id and correction_reason together")
        if self.measured_at.tzinfo is None:
            raise ValueError("measured_at needs a time zone")

    def _check_weight_limits(self) -> None:
        weights = [v for v in (self.gross, self.tare, self.net) if v is not None]
        if any(self._kg(v) > MAX_KG for v in weights):
            raise ValueError("weight is too large")
        if self.unit == "kg" and any(v != v.quantize(Decimal("0.001")) for v in weights):
            raise ValueError("kilograms have at most 3 decimals")

    def _kg(self, value: Decimal) -> Decimal:
        return value * KG_PER_TONNE if self.unit == "t" else value

    def kilograms(self) -> tuple[Decimal | None, Decimal | None, Decimal]:
        """(gross_kg, tare_kg, net_kg) in the canonical unit."""
        gross = self._kg(self.gross) if self.gross is not None else None
        tare = self._kg(self.tare) if self.tare is not None else None
        if gross is not None and tare is not None:
            net = gross - tare
        else:
            assert self.net is not None
            net = self._kg(self.net)
        if net <= 0:
            raise ValueError("net weight must be positive")
        return gross, tare, net


class WeighbridgeOut(BaseModel):
    id: uuid.UUID
    load_id: uuid.UUID
    value_basis: Literal["measured"] = "measured"
    gross_kg: Decimal | None
    tare_kg: Decimal | None
    net_kg: Decimal
    entered_unit: WeightUnit
    ticket_reference: str | None
    measured_at: datetime
    source: Literal["manual", "import", "integration"]
    supersedes_id: uuid.UUID | None
    superseded_by_id: uuid.UUID | None
    is_current: bool  # not superseded by a later correction
    correction_reason: str | None
    recorded_by: uuid.UUID | None
    created_at: datetime


class LoadCreate(Strict):
    site_id: uuid.UUID  # the receiving facility
    reference: ShortText  # ticket number, unique in the organisation
    received_at: datetime | None = None
    notes: Notes | None = None
    origin: OriginIn = Field(default_factory=OriginIn)
    weighbridge: WeighbridgeCreate | None = None  # an initial ticket, recorded with the load

    @model_validator(mode="after")
    def _initial_ticket_is_not_a_correction(self) -> Self:
        if self.weighbridge is not None and self.weighbridge.supersedes_id is not None:
            raise ValueError("a new load's ticket cannot supersede anything")
        if self.received_at is not None and self.received_at.tzinfo is None:
            raise ValueError("received_at needs a time zone")
        return self


class LoadOut(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    reference: str
    received_at: datetime
    status: LoadStatus
    notes: str | None
    origin: OriginOut
    created_at: datetime
    updated_at: datetime


class LoadDetail(LoadOut):
    weighbridge_records: list[WeighbridgeOut]


class LoadStatusUpdate(Strict):
    status: LoadStatus
