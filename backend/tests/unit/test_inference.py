"""Pure tests of the mock inference adapter and its helpers (Task 08, D-027).

No database or network service: media are ``data:`` URLs. All results are MOCK
fixtures; nothing analyses an image.
"""

from __future__ import annotations

import base64
import hashlib
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from PIL import Image
from pydantic import ValidationError

from app.modules.inference import catalog
from app.modules.inference.client import (
    FingerprintMismatch,
    InferenceNotFound,
    InferenceRejected,
    InferenceResultExpired,
    InferenceUnavailable,
)
from app.modules.inference.contract import (
    CONTRACT_VERSION,
    Box,
    FrozenMedia,
    InferenceRequest,
    MediaRef,
    ModelSelector,
    fingerprint,
    request_fingerprint,
)
from app.modules.inference.mock import MockInferenceClient
from app.modules.inference.normalise import (
    InputRef,
    InvalidResult,
    mask_png,
    mask_telemetry,
    normalise,
)
from app.modules.inference.state import terminal_status
from app.modules.reviews.schemas import (
    AddedDetectionCreate,
    GeometryIn,
    PredictionReviewCreate,
)

MODEL = ModelSelector(name="mock", version="mock-0")


def _jpeg(color: int = 120) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), (color, 0, 0)).save(out, "JPEG")
    return out.getvalue()


def _frozen(data: bytes, media_id: uuid.UUID | None = None) -> FrozenMedia:
    return FrozenMedia(media_id or uuid.uuid4(), hashlib.sha256(data).digest(), 64, 48)


def _request(
    frozen: list[FrozenMedia],
    datas: list[bytes],
    *,
    request_id: uuid.UUID | None = None,
    tasks: list[Any] | None = None,
    options: dict[str, Any] | None = None,
    url_suffix: str = "",
) -> InferenceRequest:
    spec = catalog.for_inspection("incoming_load")
    tasks = tasks or list(spec.tasks)
    options = options if options is not None else {"min_confidence": 0.25}
    fp = fingerprint(
        contract_version=CONTRACT_VERSION,
        context=spec.context,
        tasks=tasks,
        options=options,
        model=spec.model,
        media=frozen,
    )
    return InferenceRequest(
        contract_version=CONTRACT_VERSION,
        request_id=request_id or uuid.uuid4(),
        request_fingerprint=fp,
        attempt_id=uuid.uuid4(),
        context=spec.context,
        tasks=tasks,
        model=spec.model,
        options=options,
        media=[
            MediaRef(
                media_id=f.media_id,
                url="data:image/jpeg;base64," + base64.b64encode(d).decode() + url_suffix,
                url_expires_at=datetime.now(UTC) + timedelta(hours=1),
                width=f.width,
                height=f.height,
                sha256=f.sha256.hex(),
            )
            for f, d in zip(frozen, datas, strict=True)
        ],
    )


# ---------------------------------------------------------------- fingerprint


def test_fingerprint_ignores_urls_expiry_and_attempt_but_not_content() -> None:
    data = [_jpeg(10), _jpeg(20)]
    frozen = [_frozen(d) for d in data]
    one = _request(frozen, data)
    two = one.model_copy(
        update={
            "attempt_id": uuid.uuid4(),
            "media": [
                m.model_copy(
                    update={"url": m.url + "#x", "url_expires_at": m.url_expires_at + timedelta(1)}
                )
                for m in one.media
            ],
        }
    )
    assert request_fingerprint(one) == request_fingerprint(two) == one.request_fingerprint
    other_sha = [FrozenMedia(frozen[0].media_id, b"\x01" * 32, 64, 48), frozen[1]]
    other_dims = [FrozenMedia(frozen[0].media_id, frozen[0].sha256, 65, 48), frozen[1]]
    base_fp = one.request_fingerprint
    for changed in (other_sha, other_dims):
        assert _request(changed, data).request_fingerprint != base_fp
    assert _request(frozen, data, options={"min_confidence": 0.5}).request_fingerprint != base_fp
    assert _request(frozen, data, tasks=["region"]).request_fingerprint != base_fp


# ------------------------------------------------------------------- the mock


async def test_new_request_is_accepted_and_replay_does_not_infer_again() -> None:
    data = [_jpeg(1), _jpeg(2)]
    frozen = [_frozen(d) for d in data]
    request = _request(frozen, data)
    client = MockInferenceClient(retention_s=60, async_mode=True)
    first = await client.submit(request)
    assert first.status == "accepted"
    assert first.result is None
    done = await client.get(request.request_id)
    assert done.status == "succeeded"
    assert done.result is not None
    assert {r.media_id for r in done.result.results} == {f.media_id for f in frozen}
    assert done.result.model.name == "mock"
    inferred = sum(client.inferences.values())
    assert inferred == 2

    # Same id and fingerprint, fresh URLs: current state, no new inference.
    replay = await client.submit(
        _request(frozen, data, request_id=request.request_id, url_suffix="#2")
    )
    assert replay.status == "succeeded"
    assert await client.get(request.request_id) == done
    assert sum(client.inferences.values()) == inferred


async def test_same_id_with_a_different_fingerprint_is_refused() -> None:
    data = [_jpeg()]
    frozen = [_frozen(data[0])]
    request = _request(frozen, data)
    client = MockInferenceClient(retention_s=60)
    await client.submit(request)
    with pytest.raises(FingerprintMismatch):
        await client.submit(
            _request(frozen, data, request_id=request.request_id, options={"min_confidence": 0.9})
        )


async def test_a_fingerprint_that_does_not_match_the_content_is_rejected() -> None:
    data = [_jpeg()]
    request = _request([_frozen(data[0])], data)
    forged = request.model_copy(update={"request_fingerprint": "0" * 64})
    with pytest.raises(InferenceRejected):
        await MockInferenceClient(retention_s=60).submit(forged)


async def test_unknown_id_and_expiry() -> None:
    now = [100.0]
    client = MockInferenceClient(retention_s=10, clock=lambda: now[0])
    with pytest.raises(InferenceNotFound):
        await client.get(uuid.uuid4())
    data = [_jpeg()]
    request = _request([_frozen(data[0])], data)
    await client.submit(request)
    now[0] += 11
    with pytest.raises(InferenceResultExpired):
        await client.get(request.request_id)
    with pytest.raises(InferenceResultExpired):
        await client.submit(request)


async def test_transient_unavailability_is_retryable() -> None:
    data = [_jpeg()]
    client = MockInferenceClient(retention_s=60)
    client.unavailable = 1
    request = _request([_frozen(data[0])], data)
    with pytest.raises(InferenceUnavailable) as err:
        await client.submit(request)
    assert err.value.retryable
    assert (await client.submit(request)).status == "accepted"


async def test_content_that_differs_from_the_hash_fails_only_that_item() -> None:
    good, bad = _jpeg(5), _jpeg(6)
    frozen = [_frozen(good), _frozen(good)]  # the second claims `good`'s hash
    request = _request(frozen, [good, bad])
    client = MockInferenceClient(retention_s=60, async_mode=False)
    submission = await client.submit(request)
    assert submission.result is not None
    first, second = submission.result.results
    assert first.status != "error"
    assert first.error is None
    assert second.error is not None
    assert second.error.code == "media_integrity_mismatch"
    assert not second.error.retryable


async def test_the_mock_is_deterministic_per_media_id() -> None:
    data = [_jpeg(7)]
    frozen = [_frozen(data[0])]
    results = []
    for _ in range(2):
        client = MockInferenceClient(retention_s=60, async_mode=False)
        submission = await client.submit(_request(frozen, data))
        assert submission.result is not None
        results.append(submission.result.results[0].model_dump(mode="json"))
    assert results[0] == results[1]


# ------------------------------------------------------------- normalisation


def test_boxes_must_lie_inside_the_image() -> None:
    Box(x=0.1, y=0.1, w=0.5, h=0.5)
    for bad in ({"x": 0.8, "y": 0, "w": 0.5, "h": 0.5}, {"x": 0, "y": 0, "w": 0, "h": 0.5}):
        with pytest.raises(ValidationError):
            Box(**bad)


def test_mask_png_has_the_rendition_size() -> None:
    from app.modules.inference.contract import PolygonMask

    png = mask_png(PolygonMask(encoding="polygon", polygons=[[(0, 0), (1, 0), (1, 1)]]), 40, 30)
    image = Image.open(io.BytesIO(png))
    assert image.size == (40, 30)
    assert image.mode == "L"


def test_mask_telemetry_counts_foreground_pixels_and_extent_from_png() -> None:
    img = Image.new("L", (10, 8), 0)
    for y in range(2, 5):
        for x in range(3, 7):
            img.putpixel((x, y), 255)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    pixel_count, extent = mask_telemetry(buf.getvalue())
    assert pixel_count == 12
    assert extent == {"x": 0.3, "y": 0.25, "w": 0.4, "h": 0.375}

    empty_buf = io.BytesIO()
    Image.new("L", (10, 8), 0).save(empty_buf, "PNG")
    empty_count, empty_extent = mask_telemetry(empty_buf.getvalue())
    assert empty_count == 0
    assert empty_extent is None


async def _result(label_ok: bool = True) -> tuple[Any, list[InputRef], Any]:
    spec = catalog.for_inspection("incoming_load")
    data = [_jpeg(9)]
    frozen = [_frozen(data[0])]
    request = _request(frozen, data)
    client = MockInferenceClient(retention_s=60, async_mode=False)
    submission = await client.submit(request)
    assert submission.result is not None
    inputs = [InputRef(uuid.uuid4(), frozen[0].media_id, 64, 48)]
    return submission.result, inputs, (spec, request)


async def test_normalise_builds_typed_predictions_and_masks() -> None:
    result, inputs, (spec, request) = await _result()
    out = normalise(
        result,
        request_id=request.request_id,
        inputs=inputs,
        tasks=list(spec.tasks),
        spec=spec,
        mask_prefix="p/",
    )
    (outcome,) = out.outcomes
    assert outcome.status == "succeeded"
    kinds = {d.type for d in outcome.predictions}
    assert kinds <= {"region", "composition"}
    assert "composition" in kinds
    assert all(d.label_code is None for d in outcome.predictions if d.type == "composition")
    assert out.masks
    assert all(k.startswith("p/masks/") for k in out.masks)


async def test_normalise_rejects_a_result_for_another_request_or_taxonomy() -> None:
    result, inputs, (spec, request) = await _result()
    common: dict[str, Any] = {
        "inputs": inputs,
        "tasks": list(spec.tasks),
        "spec": spec,
        "mask_prefix": "p/",
    }
    with pytest.raises(InvalidResult):
        normalise(result, request_id=uuid.uuid4(), **common)
    wrong = result.model_copy(
        update={"taxonomy": result.taxonomy.model_copy(update={"id": "other"})}
    )
    with pytest.raises(InvalidResult):
        normalise(wrong, request_id=request.request_id, **common)


async def test_normalise_fails_a_single_item_for_a_label_outside_the_taxonomy() -> None:
    result, inputs, (spec, request) = await _result()
    item = result.results[0]
    regions = [item.regions[0].model_copy(update={"label": "unobtainium"})]
    bad = result.model_copy(update={"results": [item.model_copy(update={"regions": regions})]})
    out = normalise(
        bad,
        request_id=request.request_id,
        inputs=inputs,
        tasks=list(spec.tasks),
        spec=spec,
        mask_prefix="p/",
    )
    assert (out.outcomes[0].status, out.outcomes[0].error_code) == ("failed", "invalid_item_result")


async def test_normalise_marks_a_missing_item() -> None:
    result, inputs, (spec, request) = await _result()
    empty = result.model_copy(update={"results": []})
    out = normalise(
        empty,
        request_id=request.request_id,
        inputs=inputs,
        tasks=list(spec.tasks),
        spec=spec,
        mask_prefix="p/",
    )
    assert out.outcomes[0].error_code == "missing_item_result"


# ------------------------------------------------------------- state and fixtures


def test_terminal_status_rollup() -> None:
    assert terminal_status({"pending": 1, "succeeded": 2}, False) is None
    assert terminal_status({"succeeded": 3}, False) == "succeeded"
    assert terminal_status({"succeeded": 1, "failed": 1}, False) == "partially_succeeded"
    assert terminal_status({"succeeded": 1, "cancelled": 1}, True) == "partially_succeeded"
    assert terminal_status({"cancelled": 2}, True) == "cancelled"
    assert terminal_status({"failed": 1, "cancelled": 1}, True) == "cancelled"
    assert terminal_status({"failed": 2}, False) == "failed"
    assert terminal_status({"cancelled": 1}, False) == "failed"


def test_fixtures_are_labelled_mock_and_consistent() -> None:
    specs = catalog.mock_catalog()
    assert set(specs) == {"incoming_load"}
    assert catalog.for_adapter("pre_demolition", "mock") is None
    assert catalog.for_adapter("pre_demolition", "http") is None
    for spec in specs.values():
        assert spec.model.name == "mock"
        assert spec.samples
        assert catalog.for_taxonomy(spec.taxonomy_id, spec.taxonomy_version) is spec
        assert catalog.for_context(spec.context) is spec


# ----------------------------------------------------------------- review shapes


def test_review_schemas() -> None:
    PredictionReviewCreate(decision="accepted")
    PredictionReviewCreate(decision="uncertain")
    PredictionReviewCreate(decision="uncertain", comment="occluded by dust")
    PredictionReviewCreate(decision="corrected", corrected_label="brick")
    for bad in (
        {"decision": "corrected"},
        {"decision": "accepted", "corrected_label": "brick"},
        {"decision": "uncertain", "corrected_label": "brick"},
        {"decision": "rejected", "corrected_geometry": {"bbox": {"x": 0, "y": 0, "w": 1, "h": 1}}},
        {"decision": "added"},
    ):
        with pytest.raises(ValidationError):
            PredictionReviewCreate(**bad)
    with pytest.raises(ValidationError):
        GeometryIn()
    with pytest.raises(ValidationError):
        GeometryIn.model_validate(
            {"components": [{"label": "a", "fraction": 0.7}, {"label": "b", "fraction": 0.7}]}
        )
    with pytest.raises(ValidationError):
        AddedDetectionCreate.model_validate(
            {
                "type": "instance",
                "label": "door",
                "geometry": {"polygons": [[[0, 0], [1, 0], [1, 1]]]},
            }
        )
