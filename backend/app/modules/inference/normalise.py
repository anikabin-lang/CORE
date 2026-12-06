"""Turn an inference result into the application's predictions (D-027).

Pure functions: no database, no network. The handler stores the PNG masks and
the raw result under its execution prefix, then writes the predictions in the
fenced finish.

* **instance**: a countable object (a component): normalised box, optional
  mask. **region**: a material region: mask and area fraction.
  **composition**: provisional class fractions of the visible area.
* Coordinates stay normalised (0-1) in the upright rendition that was sent.
* Masks are rasterised to single-channel PNGs at the rendition's size and kept
  in object storage; the payload holds only their key, size and SHA-256
  (plus the source polygons, which are small).
* A result for another request, model contract or taxonomy is rejected as a
  whole (``invalid_inference_result``, not retried). A single item with a
  label outside the taxonomy, a task that was not asked for or a missing
  entry fails only that input (``invalid_item_result`` /
  ``missing_item_result``).
"""

from __future__ import annotations

import base64
import hashlib
import io
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from PIL import Image, ImageDraw

from app.modules.inference.catalog import ContextSpec
from app.modules.inference.contract import InferenceResult, ItemResult, PngMask, PolygonMask


class InvalidResult(Exception):
    """The whole result cannot be used."""

    code = "invalid_inference_result"


@dataclass(frozen=True, slots=True)
class InputRef:
    input_id: uuid.UUID
    media_id: uuid.UUID
    width: int  # of the rendition sent
    height: int


@dataclass(frozen=True, slots=True)
class PredictionDraft:
    input_id: uuid.UUID
    media_id: uuid.UUID
    result_index: int
    type: str
    label_code: str | None
    confidence: Decimal | None
    payload: dict[str, Any]


@dataclass(slots=True)
class InputOutcome:
    input_id: uuid.UUID
    status: str  # succeeded | failed
    error_code: str | None = None
    retryable: bool | None = None
    predictions: list[PredictionDraft] = field(default_factory=list)


@dataclass(slots=True)
class Normalised:
    outcomes: list[InputOutcome]
    masks: dict[str, bytes]  # object key -> PNG

    @property
    def prediction_count(self) -> int:
        return sum(len(o.predictions) for o in self.outcomes)


def mask_png(mask: PolygonMask, width: int, height: int) -> bytes:
    image = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(image)
    for polygon in mask.polygons:
        draw.polygon([(x * width, y * height) for x, y in polygon], fill=255)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


class _ItemInvalid(Exception):
    pass


def mask_telemetry(png: bytes) -> tuple[int, dict[str, float] | None]:
    """Deterministically count foreground mask pixels and normalised class extent from PNG bytes."""
    with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
        width, height = image.size
        counts = image.histogram()
        pixel_count = int(sum(counts[1:]))
        bbox = image.getbbox()
    if bbox is None or width <= 0 or height <= 0:
        return pixel_count, None
    left, top, right, bottom = bbox
    extent = {
        "x": round(left / width, 6),
        "y": round(top / height, 6),
        "w": round((right - left) / width, 6),
        "h": round((bottom - top) / height, 6),
    }
    return pixel_count, extent


def decoded_png(mask: PngMask, width: int, height: int) -> bytes:
    """The service's mask, accepted only as a two-valued L-mode PNG of the rendition's size."""
    if (mask.width, mask.height) != (width, height):
        raise _ItemInvalid
    try:
        png = base64.b64decode(mask.data, validate=True)
        with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
            if image.mode != "L" or image.size != (width, height):
                raise _ItemInvalid
            counts = image.histogram()
    except ValueError, OSError, Image.DecompressionBombError:
        raise _ItemInvalid from None
    if counts[0] + counts[255] != width * height:
        raise _ItemInvalid
    return png


def _confidence(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(round(value, 4)))


def normalise(
    result: InferenceResult,
    *,
    request_id: uuid.UUID,
    inputs: Sequence[InputRef],
    tasks: Sequence[str],
    spec: ContextSpec,
    mask_prefix: str,
) -> Normalised:
    if result.request_id != request_id:
        raise InvalidResult("the result is for another request")
    if (result.taxonomy.id, result.taxonomy.version) != (spec.taxonomy_id, spec.taxonomy_version):
        raise InvalidResult("the result uses another taxonomy")
    by_media: dict[uuid.UUID, ItemResult] = {}
    for entry in result.results:
        if entry.media_id in by_media:
            raise InvalidResult("the result repeats a media item")
        by_media[entry.media_id] = entry
    if not set(by_media) <= {i.media_id for i in inputs}:
        raise InvalidResult("the result names media that were not sent")

    out = Normalised(outcomes=[], masks={})
    for ref in inputs:
        item = by_media.get(ref.media_id)
        if item is None:
            out.outcomes.append(InputOutcome(ref.input_id, "failed", "missing_item_result", False))
            continue
        if item.error is not None:
            out.outcomes.append(
                InputOutcome(ref.input_id, "failed", item.error.code, item.error.retryable)
            )
            continue
        masks: dict[str, bytes] = {}
        try:
            drafts = _item_predictions(ref, item, set(tasks), spec, mask_prefix, masks)
        except _ItemInvalid:
            out.outcomes.append(InputOutcome(ref.input_id, "failed", "invalid_item_result", False))
            continue
        out.masks.update(masks)
        out.outcomes.append(InputOutcome(ref.input_id, "succeeded", predictions=drafts))
    return out


def _item_predictions(
    ref: InputRef,
    item: ItemResult,
    tasks: set[str],
    spec: ContextSpec,
    mask_prefix: str,
    masks: dict[str, bytes],
) -> list[PredictionDraft]:
    def check_label(label: str) -> str:
        if label not in spec.labels:
            raise _ItemInvalid
        return label

    def store_mask(index: int, mask: PolygonMask | PngMask) -> dict[str, Any]:
        if isinstance(mask, PngMask):
            png = decoded_png(mask, ref.width, ref.height)
        else:
            png = mask_png(mask, ref.width, ref.height)
        key = f"{mask_prefix}masks/{ref.media_id}/{index}.png"
        pixel_count, extent = mask_telemetry(png)
        masks[key] = png
        return {
            "key": key,
            "format": "png",
            "width": ref.width,
            "height": ref.height,
            "sha256": hashlib.sha256(png).hexdigest(),
            "pixel_count": pixel_count,
            "extent": extent,
        }

    if (item.instances and "instance" not in tasks) or (item.regions and "region" not in tasks):
        raise _ItemInvalid
    if item.composition is not None and "composition" not in tasks:
        raise _ItemInvalid

    drafts: list[PredictionDraft] = []
    index = 0
    for instance in item.instances:
        payload: dict[str, Any] = {
            "bbox": instance.bbox.model_dump(),
            "mask": store_mask(index, instance.mask) if instance.mask else None,
        }
        drafts.append(
            PredictionDraft(
                ref.input_id,
                ref.media_id,
                index,
                "instance",
                check_label(instance.label),
                _confidence(instance.confidence),
                payload,
            )
        )
        index += 1
    for region in item.regions:
        payload = {
            "area_fraction": region.area_fraction,
            "mask": store_mask(index, region.mask),
            "polygons": None
            if isinstance(region.mask, PngMask)
            else [[list(p) for p in polygon] for polygon in region.mask.polygons],
        }
        drafts.append(
            PredictionDraft(
                ref.input_id,
                ref.media_id,
                index,
                "region",
                check_label(region.label),
                _confidence(region.confidence),
                payload,
            )
        )
        index += 1
    if item.composition is not None:
        components = [
            {"label": check_label(c.label), "fraction": c.fraction, "confidence": c.confidence}
            for c in item.composition.components
        ]
        drafts.append(
            PredictionDraft(
                ref.input_id,
                ref.media_id,
                index,
                "composition",
                None,
                None,
                {"basis": item.composition.basis, "components": components},
            )
        )
    return drafts
