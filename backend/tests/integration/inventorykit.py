"""Inventory test kit: reviewed (MOCK) detections on a pre-demolition survey."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Any

from app.modules.inventory.service import InventoryService
from app.modules.reviews.schemas import PredictionReviewCreate
from app.modules.reviews.service import ReviewService
from tests.integration.inferencekit import Rig, predictions_of
from tests.integration.mediakit import Tenant


@dataclass
class Detections:
    rig: Rig
    t: Tenant
    survey: uuid.UUID
    inspection: uuid.UUID
    media: list[uuid.UUID]
    predictions: list[Any]  # instance predictions of the mock run, one or more per photo

    @property
    def inventory(self) -> InventoryService:
        return InventoryService(self.rig.db)

    async def review(
        self, prediction_id: uuid.UUID, decision: str, label: str | None = None
    ) -> uuid.UUID:
        out = await ReviewService(self.rig.db).review_prediction(
            self.t.ctx,
            prediction_id,
            PredictionReviewCreate(decision=decision, corrected_label=label),  # type: ignore[arg-type]
            None,
        )
        return out.id

    def of_media(self, media_id: uuid.UUID) -> list[Any]:
        return [p for p in self.predictions if p.media_asset_id == media_id]


def _fixture_index(media_id: uuid.UUID, samples: int = 3) -> int:
    """The mock's fixture choice for a photo (same rule as ``mock._fixture_result``)."""
    return int.from_bytes(hashlib.sha256(media_id.bytes).digest()[:4]) % samples


async def detections(rig: Rig, t: Tenant, photos: int = 8) -> Detections:
    """Upload photos to the survey's open inspection, run the MOCK model, return its instances.

    The mock picks a fixture per photo from the (random) media id, and one of the three
    pre-demolition fixtures has no instances. So that tests do not depend on luck, photos
    are added until the run holds both the 3-instance and the 2-instance fixture.
    """
    inspection = t.domain.survey_inspection
    media = await rig.images(t, photos, inspection)
    while not {0, 1} <= {_fixture_index(m) for m in media}:
        media += await rig.images(t, 1, inspection, start=len(media))
    run = await rig.start(t, inspection, media)
    await rig.run_all()
    preds = [p for p in await predictions_of(rig.db, t.org.id, run.id) if p.type == "instance"]
    assert len(preds) >= 3, "the mock fixtures should give several instances"
    return Detections(rig, t, t.domain.survey, inspection, media, preds)
