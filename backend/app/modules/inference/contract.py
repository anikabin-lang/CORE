"""Inference request and result: the application's **draft** (API_CONTRACTS.md §4, D-027).

PENDING ANIKA. These models mirror the application's proposal in
API_CONTRACTS §4 so that the HTTP adapter and the normaliser have one shape to
work with. They are not the shared contract: D-004 (the application uses only
the types in ``contracts/inference/vN``) is unchanged, no schema has been
published there, and how a draft is marked is open (D-021). Once Anika agrees,
these models are generated from ``contracts/inference/v1`` instead.

Nothing outside ``app.modules.inference`` reads these wire shapes: results are
normalised into ``prediction`` rows before the rest of the application sees
them.

Coordinates are normalised to 0-1 in the upright rendition that was sent
(origin top-left; x to the right, y down).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

CONTRACT_VERSION = "1.0-draft.2"

TaskName = Literal["instance", "region", "composition"]
TASKS: tuple[TaskName, ...] = ("instance", "region", "composition")

Unit = Annotated[float, Field(ge=0, le=1)]
Label = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,99}$")]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_EPSILON = 1e-6


class _Wire(BaseModel):
    # Minor contract versions may add optional fields (API_CONTRACTS §4.4).
    model_config = ConfigDict(extra="ignore", frozen=True)


class Box(_Wire):
    x: Unit
    y: Unit
    w: Unit
    h: Unit

    @model_validator(mode="after")
    def _inside(self) -> Box:
        if self.x + self.w > 1 + _EPSILON or self.y + self.h > 1 + _EPSILON:
            raise ValueError("box extends outside the image")
        if self.w == 0 or self.h == 0:
            raise ValueError("box has no area")
        return self


Point = tuple[Unit, Unit]


class PolygonMask(_Wire):
    """Mask encoding in transit is pending Anika (COCO RLE proposed). The
    service sends PNG masks; the application stores every mask as a PNG."""

    encoding: Literal["polygon"]
    polygons: list[Annotated[list[Point], Field(min_length=3)]] = Field(min_length=1)


class PngMask(_Wire):
    """A single-channel PNG (0 and 255) at the size of the rendition sent, in
    base64 (contract 1.0-draft.2, D-046)."""

    encoding: Literal["png_base64"]
    data: str = Field(min_length=1, max_length=8_000_000)
    width: int = Field(ge=1, le=20000)
    height: int = Field(ge=1, le=20000)


RegionMask = Annotated[PolygonMask | PngMask, Field(discriminator="encoding")]


class Instance(_Wire):
    """A countable object (a component): box, optional mask."""

    label: Label
    confidence: Unit
    bbox: Box
    mask: PolygonMask | None = None


class Region(_Wire):
    """A material region (semantic segmentation): mask required."""

    label: Label
    # Absent when the model has no calibrated confidence: never invented.
    confidence: Unit | None = None
    area_fraction: Unit
    mask: RegionMask


class CompositionPart(_Wire):
    label: Label
    fraction: Unit
    confidence: Unit | None = None


class Composition(_Wire):
    basis: Literal["visible_area_fraction"]
    components: list[CompositionPart] = Field(min_length=1)

    @model_validator(mode="after")
    def _sums_to_at_most_one(self) -> Composition:
        if sum(c.fraction for c in self.components) > 1 + 1e-3:
            raise ValueError("fractions add up to more than 1")
        return self


class ItemError(_Wire):
    code: Code
    retryable: bool


class ItemResult(_Wire):
    """The outcome for one media item (per-media status, API_CONTRACTS §4)."""

    media_id: uuid.UUID
    status: Literal["ok", "error"]
    error: ItemError | None = None
    instances: list[Instance] = Field(default_factory=list)
    regions: list[Region] = Field(default_factory=list)
    composition: Composition | None = None

    @model_validator(mode="after")
    def _error_iff_failed(self) -> ItemResult:
        if (self.status == "error") != (self.error is not None):
            raise ValueError("an error item carries an error, and only an error item")
        return self


class ModelInfo(_Wire):
    name: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=100)
    weights_id: str | None = Field(default=None, max_length=200)


class TaxonomyRef(_Wire):
    id: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=50)


class InferenceResult(_Wire):
    contract_version: str
    request_id: uuid.UUID
    status: Literal["succeeded", "partially_succeeded", "failed"]
    model: ModelInfo
    taxonomy: TaxonomyRef
    results: list[ItemResult]
    timing_ms: int | None = None


class MediaRef(_Wire):
    media_id: uuid.UUID
    url: str  # signed GET, fresh for every attempt; not part of the identity
    url_expires_at: datetime
    content_type: Literal["image/jpeg"] = "image/jpeg"
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    sha256: Sha256Hex


class ModelSelector(_Wire):
    name: str
    version: str


class InferenceRequest(_Wire):
    contract_version: str
    request_id: uuid.UUID  # model_run_chunk.id: stable across attempts
    request_fingerprint: Sha256Hex
    attempt_id: uuid.UUID  # job_execution.id: logs only
    context: str
    tasks: list[TaskName]
    model: ModelSelector
    media: list[MediaRef] = Field(min_length=1)
    options: dict[str, Any] = Field(default_factory=dict)


Status = Literal["accepted", "running", "succeeded", "partially_succeeded", "failed"]
FINAL: frozenset[str] = frozenset({"succeeded", "partially_succeeded", "failed"})


class Submission(_Wire):
    """The service's answer to a POST or GET: the current state, and the result
    once it is final."""

    request_id: uuid.UUID
    status: Status
    result: InferenceResult | None = None


@dataclass(frozen=True, slots=True)
class FrozenMedia:
    """What identifies one input of a request (DATA_FLOW.md §5.2)."""

    media_id: uuid.UUID
    sha256: bytes
    width: int
    height: int


def fingerprint(
    *,
    contract_version: str,
    context: str,
    tasks: Sequence[str],
    options: dict[str, Any],
    model: ModelSelector,
    media: Sequence[FrozenMedia],
) -> str:
    """SHA-256 of the canonical JSON (sorted keys, no whitespace) of what the
    request asks for. Signed URLs, their expiry and the attempt id are left
    out, so every attempt of a chunk has the same fingerprint."""
    canonical = {
        "contract_version": contract_version,
        "context": context,
        "tasks": list(tasks),
        "options": options,
        "model": {"name": model.name, "version": model.version},
        "media": [
            {
                "media_id": str(m.media_id),
                "sha256": m.sha256.hex(),
                "width": m.width,
                "height": m.height,
            }
            for m in media
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def request_fingerprint(request: InferenceRequest) -> str:
    """The fingerprint of a request's content (what a service can check)."""
    return fingerprint(
        contract_version=request.contract_version,
        context=request.context,
        tasks=request.tasks,
        options=request.options,
        model=request.model,
        media=[
            FrozenMedia(m.media_id, bytes.fromhex(m.sha256), m.width, m.height)
            for m in request.media
        ],
    )
