"""Inventory test kit: historical detections on a historical pre-demolition survey."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from app.core.tenancy import tenant_session
from app.modules.inference import catalog
from app.modules.inference import repository as inf_repo
from app.modules.inference.contract import CONTRACT_VERSION
from app.modules.inference.normalise import PredictionDraft
from app.modules.inventory.service import InventoryService
from app.modules.jobs import service as jobs
from app.modules.jobs.kinds import JobKind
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
    predictions: list[Any]  # instance predictions of the historical run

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


async def detections(rig: Rig, t: Tenant, photos: int = 4) -> Detections:
    """Seed uploaded photos plus historical pre-demolition instance predictions in PostgreSQL."""
    inspection = t.domain.survey_inspection
    media = await rig.images(t, max(photos, 4), inspection)
    spec = catalog.for_legacy_components()
    run_id = uuid.uuid7()
    chunk_id = uuid.uuid7()
    async with tenant_session(rig.db, t.ctx) as s:
        eligible = await inf_repo.eligible_media(s, t.org.id, inspection, media)
        await inf_repo.insert_run(
            s,
            {
                "id": run_id,
                "org": t.org.id,
                "inspection_id": inspection,
                "context": spec.context,
                "tasks": list(spec.tasks),
                "options": {},
                "retry_of": None,
                "adapter": "http",
                "source": "live",
                "contract_version": CONTRACT_VERSION,
                "model_name": spec.model.name,
                "model_version": spec.model.version,
                "taxonomy_id": spec.taxonomy_id,
                "taxonomy_version": spec.taxonomy_version,
                "input_count": len(eligible),
                "requested_by": t.admin.user_id,
            },
        )
        await inf_repo.insert_chunk(s, t.org.id, chunk_id, run_id, 1, "0" * 64)
        input_rows = [
            {
                "id": uuid.uuid7(),
                "org": t.org.id,
                "run": run_id,
                "chunk": chunk_id,
                "inspection": inspection,
                "media": row["id"],
                "ordinal": idx,
                "rendition_key": row["rendition_key"],
                "sha256": row["rendition_sha256"],
                "width": row["rendition_width"],
                "height": row["rendition_height"],
                "preprocessing_version": row["rendition_version"],
            }
            for idx, row in enumerate(eligible)
        ]
        await inf_repo.insert_inputs(s, input_rows)
        await inf_repo.start_chunk(s, t.org.id, chunk_id)
        await jobs.enqueue(
            s,
            t.org.id,
            JobKind.INFERENCE_CHUNK,
            model_run_chunk_id=chunk_id,
            max_attempts=1,
        )

    claim = await jobs.claim(rig.db, "inventorykit", [JobKind.INFERENCE_CHUNK], lease_s=60)
    assert claim is not None
    drafts = [
        PredictionDraft(
            input_id=input_rows[0]["id"],
            media_id=input_rows[0]["media"],
            result_index=0,
            type="instance",
            label_code="door",
            confidence=Decimal("0.91"),
            payload={"bbox": {"x": 0.1, "y": 0.2, "w": 0.2, "h": 0.5}},
        ),
        PredictionDraft(
            input_id=input_rows[0]["id"],
            media_id=input_rows[0]["media"],
            result_index=1,
            type="instance",
            label_code="window",
            confidence=Decimal("0.78"),
            payload={"bbox": {"x": 0.5, "y": 0.2, "w": 0.3, "h": 0.25}},
        ),
        PredictionDraft(
            input_id=input_rows[1]["id"],
            media_id=input_rows[1]["media"],
            result_index=0,
            type="instance",
            label_code="steel_beam",
            confidence=Decimal("0.86"),
            payload={"bbox": {"x": 0.05, "y": 0.1, "w": 0.8, "h": 0.1}},
        ),
        PredictionDraft(
            input_id=input_rows[1]["id"],
            media_id=input_rows[1]["media"],
            result_index=1,
            type="instance",
            label_code="timber_beam",
            confidence=Decimal("0.64"),
            payload={"bbox": {"x": 0.05, "y": 0.4, "w": 0.7, "h": 0.08}},
        ),
    ]

    async def _apply(s: Any) -> None:
        run_row = await inf_repo.get_run(s, t.org.id, run_id, lock=True)
        assert run_row is not None
        provenance = {
            "taxonomy_id": spec.taxonomy_id,
            "taxonomy_version": spec.taxonomy_version,
            "contract_version": CONTRACT_VERSION,
            "model_name": spec.model.name,
            "model_version": spec.model.version,
        }
        await inf_repo.insert_predictions(
            s, t.org.id, run_row, chunk_id, claim.execution_id, provenance, drafts
        )
        for row in input_rows:
            await s.execute(
                text(
                    "UPDATE core.model_run_input SET status = 'succeeded', finished_at = now() "
                    "WHERE organization_id = :org AND id = :id"
                ),
                {"org": t.org.id, "id": row["id"]},
            )
        await inf_repo.complete_chunk(
            s,
            t.org.id,
            chunk_id,
            claim.execution_id,
            f"orgs/{t.org.id}/model-runs/{run_id}/chunks/{chunk_id}/executions/{claim.execution_id}/raw_result.json",
        )
        await s.execute(
            text(
                "UPDATE core.model_run SET status = 'succeeded', started_at = now(), "
                "finished_at = now() WHERE organization_id = :org AND id = :id"
            ),
            {"org": t.org.id, "id": run_id},
        )

    await jobs.finish(rig.db, claim, _apply)
    preds = [p for p in await predictions_of(rig.db, t.org.id, run_id) if p.type == "instance"]
    assert len(preds) == 4
    return Detections(rig, t, t.domain.survey, inspection, media, preds)
