"""The HTTP adapter end to end against PostgreSQL and SeaweedFS (D-046).

A stub inference service on a loopback port stands in for ``ml/serving``: it
speaks the contract, fetches the real renditions through the signed URLs and
answers with fixed masks. No model is involved.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import threading
import urllib.request
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from PIL import Image

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import NotFound, ValidationFailed
from app.core.storage import ObjectStorage
from app.modules.inference.handler import InferenceChunkHandler
from app.modules.inference.http import HttpInferenceClient
from app.modules.inference.service import ModelRunService
from app.modules.jobs.service import Outcome
from app.modules.media.service import MediaService
from app.modules.reviews.schemas import AddedDetectionCreate, PredictionReviewCreate
from app.modules.reviews.service import ReviewService
from tests.integration.inferencekit import Rig, chunks_of, inputs_of, predictions_of, run_status
from tests.integration.jobkit import drain, make_due
from tests.integration.mediakit import Tenant

MODEL = {"name": "core-seg-e2-seed123-repro", "version": "v1.0"}
TAXONOMY = {"id": "core-materials-cdwseg", "version": "0.1"}


def png(width: int, height: int, left: bool) -> str:
    image = Image.new("L", (width, height), 0)
    half = width // 2
    image.paste(255, (0, 0, half, height) if left else (half, 0, width, height))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


@dataclass
class StubService:
    mode: str = "ok"  # ok | busy | bad_mask | other_model
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    url: str = ""

    def answer(self, request: dict[str, Any]) -> dict[str, Any]:
        items = []
        for media in request["media"]:
            data = urllib.request.urlopen(media["url"]).read()  # noqa: S310
            assert hashlib.sha256(data).hexdigest() == media["sha256"]
            w, h = media["width"], media["height"]
            mw = w + 1 if self.mode == "bad_mask" else w
            regions = [
                {
                    "label": label,
                    "confidence": None,
                    "area_fraction": 0.5,
                    "mask": {
                        "encoding": "png_base64",
                        "data": png(mw, h, left),
                        "width": mw,
                        "height": h,
                    },
                }
                for label, left in (("timber", True), ("container", False))
            ]
            composition = {
                "basis": "visible_area_fraction",
                "components": [{"label": "timber", "fraction": 1.0}],
            }
            items.append(
                {
                    "media_id": media["media_id"],
                    "status": "ok",
                    "regions": regions,
                    "composition": composition,
                }
            )
        model = {**MODEL, "version": "v9"} if self.mode == "other_model" else MODEL
        result = {
            "contract_version": request["contract_version"],
            "request_id": request["request_id"],
            "status": "succeeded",
            "model": model,
            "taxonomy": TAXONOMY,
            "results": items,
            "timing_ms": 1,
        }
        return {"request_id": request["request_id"], "status": "succeeded", "result": result}


@pytest.fixture
def service() -> Iterator[StubService]:
    stub = StubService()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if stub.mode == "busy":
                self.send_error(503)
                return
            body = json.dumps(stub.answer(request)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stub.url = f"http://127.0.0.1:{server.server_port}"
    yield stub
    server.shutdown()


@pytest.fixture
async def live(
    app_db: Database, inference_settings: Settings, storage: ObjectStorage, service: StubService
) -> Rig:
    await drain(app_db)
    settings = inference_settings.model_copy(
        update={"inference_adapter": "http", "inference_url": service.url}
    )
    client = HttpInferenceClient(settings.inference_url)
    return Rig(
        db=app_db,
        settings=settings,
        storage=storage,
        media=MediaService(app_db, settings, storage),
        runs=ModelRunService(app_db, settings, storage),
        client=client,  # type: ignore[arg-type]
        handler=InferenceChunkHandler(app_db, storage, settings, client),
    )


async def _run(rig: Rig, t: Tenant, count: int = 1) -> tuple[uuid.UUID, list[uuid.UUID]]:
    inspection = t.domain.load_inspection
    media = await rig.images(t, count, inspection)
    run = await rig.start(t, inspection)
    return run.id, media


async def test_a_live_run_is_stored_with_masks_and_no_invented_confidence(
    live: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, b = two_orgs
    run_id, _ = await _run(live, a)
    assert await live.run_all() == [Outcome.SUCCEEDED]

    run = await live.runs.get(a.ctx, run_id)
    assert (run.status, run.source, run.adapter) == ("succeeded", "live", "http")
    assert (run.model.name, run.model.version) == (MODEL["name"], MODEL["version"])
    stored = await predictions_of(live.db, a.org.id, run_id)
    assert {(p.type, p.label_code, p.confidence) for p in stored} == {
        ("region", "timber", None),
        ("region", "container", None),
        ("composition", None, None),
    }
    assert {(p.taxonomy_id, p.taxonomy_version) for p in stored} == {tuple(TAXONOMY.values())}
    (item,) = await inputs_of(live.db, a.org.id, run_id)
    for p in (p for p in stored if p.type == "region"):
        mask = p.payload["mask"]
        assert mask["key"].startswith(f"orgs/{a.org.id}/model-runs/{run_id}/")
        assert (mask["width"], mask["height"]) == (item.rendition_width, item.rendition_height)
        data = await live.storage.get_bytes(mask["key"], 10_000_000)
        assert hashlib.sha256(data).hexdigest() == mask["sha256"]
    out = await live.runs.predictions(
        a.ctx, run_id, media_id=None, type_="region", cursor=None, limit=50
    )
    assert all(p.confidence is None and p.mask and p.mask.url for p in out.items)

    # another organisation sees neither the run nor a prediction
    with pytest.raises(NotFound):
        await live.runs.get(b.ctx, run_id)
    with pytest.raises(NotFound):
        await live.runs.prediction(b.ctx, out.items[0].id)


async def test_reviews_are_added_beside_the_unchanged_prediction(
    live: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    run_id, media = await _run(live, t)
    await live.run_all()
    before = await predictions_of(live.db, t.org.id, run_id)
    timber = next(p for p in before if p.label_code == "timber")
    reviews = ReviewService(live.db, "http")

    correction = PredictionReviewCreate(decision="corrected", corrected_label="concrete")
    await reviews.review_prediction(t.ctx, timber.id, correction, None)
    with pytest.raises(ValidationFailed):
        await reviews.review_prediction(
            t.ctx,
            timber.id,
            PredictionReviewCreate(decision="corrected", corrected_label="brick"),
            None,
        )
    added = AddedDetectionCreate(
        type="region",
        label="textile",
        geometry={"polygons": [[[0.1, 0.1], [0.2, 0.1], [0.2, 0.2]]]},  # type: ignore[arg-type]
    )
    review = await reviews.add_detection(t.ctx, media[0], added, None)
    assert (review.taxonomy_id, review.taxonomy_version) == tuple(TAXONOMY.values())
    after = await predictions_of(live.db, t.org.id, run_id)
    assert [tuple(p) for p in after] == [tuple(p) for p in before]


async def test_a_busy_service_is_retried(
    live: Rig, two_orgs: tuple[Tenant, Tenant], service: StubService
) -> None:
    t, _ = two_orgs
    service.mode = "busy"
    run_id, _ = await _run(live, t)
    assert await live.run_once() is Outcome.RESCHEDULED
    service.mode = "ok"
    (chunk,) = await chunks_of(live.db, t.org.id, run_id)
    await make_due(live.db, t.org.id, chunk.job_id)
    assert await live.run_once() is Outcome.SUCCEEDED
    assert await run_status(live.db, t.org.id, run_id) == "succeeded"


@pytest.mark.parametrize("mode", ["bad_mask", "other_model"])
async def test_an_invalid_result_stores_no_prediction(
    live: Rig, two_orgs: tuple[Tenant, Tenant], service: StubService, mode: str
) -> None:
    t, _ = two_orgs
    service.mode = mode
    run_id, _ = await _run(live, t)
    await live.run_all()
    assert await run_status(live.db, t.org.id, run_id) == "failed"
    assert await predictions_of(live.db, t.org.id, run_id) == []


async def test_a_live_run_is_never_answered_by_the_mock(
    live: Rig, rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    run_id, _ = await _run(live, t)
    await rig.run_all()  # the mock adapter's handler claims the job
    assert await run_status(live.db, t.org.id, run_id) == "failed"
    assert await predictions_of(live.db, t.org.id, run_id) == []


async def test_a_context_without_a_real_model_is_refused_not_mocked(
    live: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    inspection = t.domain.survey_inspection
    await live.images(t, 1, inspection)
    with pytest.raises(ValidationFailed):
        await live.start(t, inspection)
