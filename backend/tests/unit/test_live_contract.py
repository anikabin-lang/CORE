"""The application's side of contracts/inference/v1 (D-046)."""

from __future__ import annotations

import json
import uuid

import pytest

from app.core.config import Settings
from app.modules.inference import catalog
from app.modules.inference.client import InferenceUnavailable
from app.modules.inference.contract import (
    CONTRACT_VERSION,
    FrozenMedia,
    InferenceRequest,
    InferenceResult,
    fingerprint,
)
from app.modules.inference.http import HttpInferenceClient


def _example(name: str) -> str:
    return (catalog.CONTRACT / "examples" / name).read_text(encoding="utf-8")


def test_examples_parse_and_the_fingerprint_is_the_shared_one() -> None:
    request = InferenceRequest.model_validate_json(_example("request.json"))
    result = InferenceResult.model_validate_json(_example("result.json"))
    assert request.contract_version == result.contract_version == CONTRACT_VERSION
    assert request.request_fingerprint == fingerprint(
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


def test_the_live_catalog_is_the_contract() -> None:
    spec = catalog.for_adapter("incoming_load", "http")
    taxonomy = json.loads((catalog.CONTRACT / "taxonomy.json").read_text(encoding="utf-8"))
    assert spec is not None
    assert spec.labels == {c["code"] for c in taxonomy["classes"]}
    assert catalog.for_context(spec.context, "live") == spec
    assert catalog.for_context(spec.context) != spec  # the mock keeps its own
    assert catalog.for_adapter("pre_demolition", "http") is None
    assert catalog.for_adapter("pre_demolition", "mock") is None
    assert catalog.for_taxonomy(spec.taxonomy_id, spec.taxonomy_version) == spec


def test_the_mock_stays_the_default_adapter() -> None:
    assert Settings(_env_file=None).inference_adapter == "mock"


async def test_an_unreachable_service_is_retryable() -> None:
    client = HttpInferenceClient("http://127.0.0.1:1", timeout_s=2)
    with pytest.raises(InferenceUnavailable) as caught:
        await client.get(uuid.uuid4())
    assert caught.value.retryable
