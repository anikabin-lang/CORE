"""Human reviews: accept, correct, reject a prediction; add a missed detection
(DATABASE.md §4.5-4.6, DATA_FLOW.md §2 and §8, D-003, D-016, D-027).

Reviews are append-only: every decision is a new row (organisation,
reviewer, decision, time), the history is kept, and a prediction's current
status is its latest review. Predictions themselves never change.

A review is about an image. It does not create a physical component: that is
the component inventory (Task 09), built from reviewed detections by a
person, never from a raw prediction.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.db import Database
from app.core.errors import NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.pagination import Page, page
from app.core.tenancy import TenantContext, tenant_session
from app.modules.identity.permissions import Permission, authorize
from app.modules.inference import catalog
from app.modules.reviews.schemas import AddedDetectionCreate, PredictionReviewCreate, ReviewOut

log = get_logger("app.reviews")

_REVIEW = (
    "id, prediction_id, media_asset_id, decision, prediction_type, taxonomy_id, "
    "taxonomy_version, corrected_label_code, corrected_payload, comment, reviewer_id, created_at"
)


def _invalid(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(errors=[{"field": field, "message": message}])


def _out(row: RowMapping) -> ReviewOut:
    return ReviewOut(
        id=row["id"],
        prediction_id=row["prediction_id"],
        media_asset_id=row["media_asset_id"],
        decision=row["decision"],
        type=row["prediction_type"],
        taxonomy_id=row["taxonomy_id"],
        taxonomy_version=row["taxonomy_version"],
        corrected_label=row["corrected_label_code"],
        corrected_payload=row["corrected_payload"],
        comment=row["comment"],
        reviewer_id=row["reviewer_id"],
        created_at=row["created_at"],
    )


def _labels(taxonomy_id: str, taxonomy_version: str) -> frozenset[str]:
    spec = catalog.for_taxonomy(taxonomy_id, taxonomy_version)
    if spec is None:  # a taxonomy the application no longer knows
        raise _invalid("corrected_label", "the prediction's taxonomy is not available")
    return spec.labels


class ReviewService:
    def __init__(self, db: Database, inference_adapter: str = "mock") -> None:
        self.db = db
        self.inference_adapter = inference_adapter

    async def review_prediction(
        self,
        ctx: TenantContext,
        prediction_id: uuid.UUID,
        body: PredictionReviewCreate,
        rid: str | None,
    ) -> ReviewOut:
        authorize(ctx, Permission.REVIEW_SUBMIT)
        async with tenant_session(self.db, ctx) as s:
            prediction = (
                (
                    await s.execute(
                        text(
                            "SELECT id, media_asset_id, type, taxonomy_id, taxonomy_version "
                            "FROM core.prediction WHERE organization_id = :org AND id = :id"
                        ),
                        {"org": ctx.org_id, "id": prediction_id},
                    )
                )
                .mappings()
                .first()
            )
            if prediction is None:
                raise NotFound("Prediction not found.")
            payload = self._correction(prediction, body)
            row = await self._insert(
                s,
                ctx,
                {
                    "prediction_id": prediction_id,
                    "media_asset_id": prediction["media_asset_id"],
                    "decision": body.decision,
                    "prediction_type": None,
                    "taxonomy_id": prediction["taxonomy_id"],
                    "taxonomy_version": prediction["taxonomy_version"],
                    "corrected_label_code": body.corrected_label,
                    "corrected_payload": payload,
                    "comment": body.comment,
                },
                rid,
            )
        return _out(row)

    @staticmethod
    def _correction(prediction: RowMapping, body: PredictionReviewCreate) -> dict[str, Any] | None:
        type_ = prediction["type"]
        labels = _labels(prediction["taxonomy_id"], prediction["taxonomy_version"])
        if body.corrected_label is not None:
            if type_ == "composition":
                raise _invalid("corrected_label", "a composition has no single label")
            if body.corrected_label not in labels:
                raise _invalid("corrected_label", "not a label of the prediction's taxonomy")
        geometry = body.corrected_geometry
        if geometry is None:
            return None
        expected = {"instance": "bbox", "region": "polygons", "composition": "components"}[type_]
        if getattr(geometry, expected) is None:
            raise _invalid("corrected_geometry", f"a {type_} is corrected with {expected}")
        if geometry.components is not None:
            for i, c in enumerate(geometry.components):
                if c.label not in labels:
                    raise _invalid(f"corrected_geometry.components[{i}].label", "unknown label")
        return geometry.payload()

    async def add_detection(
        self,
        ctx: TenantContext,
        media_id: uuid.UUID,
        body: AddedDetectionCreate,
        rid: str | None,
    ) -> ReviewOut:
        authorize(ctx, Permission.REVIEW_SUBMIT)
        async with tenant_session(self.db, ctx) as s:
            media = (
                (
                    await s.execute(
                        text(
                            "SELECT m.id, m.kind, m.status, i.context FROM core.media_asset m "
                            "LEFT JOIN core.inspection i ON i.organization_id = m.organization_id "
                            "AND i.id = m.inspection_id "
                            "WHERE m.organization_id = :org AND m.id = :id"
                        ),
                        {"org": ctx.org_id, "id": media_id},
                    )
                )
                .mappings()
                .first()
            )
            if media is None:
                raise NotFound("Media not found.")
            if media["kind"] != "image" or media["status"] != "uploaded" or not media["context"]:
                raise _invalid("media", "only uploaded inspection images can be reviewed")
            # Only active after-demolition inspections accept new detections.
            spec = catalog.for_adapter(media["context"], self.inference_adapter)
            if spec is None:
                raise _invalid(
                    "inspection_id",
                    "adding detections is only supported for after-demolition inspections",
                )
            if body.label not in spec.labels:
                raise _invalid(
                    "label", f"not a label of {spec.taxonomy_id} {spec.taxonomy_version}"
                )
            row = await self._insert(
                s,
                ctx,
                {
                    "prediction_id": None,
                    "media_asset_id": media_id,
                    "decision": "added",
                    "prediction_type": body.type,
                    "taxonomy_id": spec.taxonomy_id,
                    "taxonomy_version": spec.taxonomy_version,
                    "corrected_label_code": body.label,
                    "corrected_payload": body.geometry.payload(),
                    "comment": body.comment,
                },
                rid,
            )
        return _out(row)

    async def _insert(
        self, s: AsyncSession, ctx: TenantContext, values: dict[str, Any], rid: str | None
    ) -> RowMapping:
        assert ctx.user_id is not None, "a review always has a reviewer"
        review_id = uuid.uuid7()
        payload = values["corrected_payload"]
        row = (
            (
                await s.execute(
                    text(
                        "INSERT INTO core.human_review (id, organization_id, prediction_id, "
                        "media_asset_id, reviewer_id, decision, prediction_type, taxonomy_id, "
                        "taxonomy_version, corrected_label_code, corrected_payload, comment) "
                        "VALUES (:id, :org, :prediction_id, :media_asset_id, :reviewer, "
                        ":decision, :prediction_type, :taxonomy_id, :taxonomy_version, "
                        ":corrected_label_code, CAST(:payload AS jsonb), :comment) "
                        f"RETURNING {_REVIEW}"
                    ),
                    {
                        **values,
                        "id": review_id,
                        "org": ctx.org_id,
                        "reviewer": ctx.user_id,
                        "payload": json.dumps(payload) if payload is not None else None,
                    },
                )
            )
            .mappings()
            .one()
        )
        # The comment is free text and stays out of the audit log.
        await record_audit(
            s,
            ctx,
            action="review.submitted",
            entity_type="human_review",
            entity_id=review_id,
            changes={
                "prediction_id": values["prediction_id"],
                "media_asset_id": values["media_asset_id"],
                "decision": values["decision"],
                "corrected_label": values["corrected_label_code"],
            },
            request_id=rid,
        )
        log.info("review.submitted", review_id=str(review_id), decision=values["decision"])
        return row

    async def list_for_prediction(
        self, ctx: TenantContext, prediction_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
    ) -> Page[ReviewOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            exists = await s.execute(
                text("SELECT 1 FROM core.prediction WHERE organization_id = :org AND id = :id"),
                {"org": ctx.org_id, "id": prediction_id},
            )
            if exists.first() is None:
                raise NotFound("Prediction not found.")
            rows = await self._list(s, ctx, "prediction_id", prediction_id, cursor, limit)
        return page(rows, limit, _out, lambda r: r["id"])

    async def list_for_media(
        self, ctx: TenantContext, media_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
    ) -> Page[ReviewOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            exists = await s.execute(
                text("SELECT 1 FROM core.media_asset WHERE organization_id = :org AND id = :id"),
                {"org": ctx.org_id, "id": media_id},
            )
            if exists.first() is None:
                raise NotFound("Media not found.")
            rows = await self._list(s, ctx, "media_asset_id", media_id, cursor, limit)
        return page(rows, limit, _out, lambda r: r["id"])

    @staticmethod
    async def _list(
        s: AsyncSession,
        ctx: TenantContext,
        column: str,
        value: uuid.UUID,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> list[RowMapping]:
        assert column in ("prediction_id", "media_asset_id")  # fixed names, never input
        rows = await s.execute(
            text(
                f"SELECT {_REVIEW} FROM core.human_review WHERE organization_id = :org "
                f"AND {column} = :value "
                "AND (CAST(:cursor AS uuid) IS NULL OR id < CAST(:cursor AS uuid)) "
                "ORDER BY id DESC LIMIT :limit"
            ),
            {"org": ctx.org_id, "value": value, "cursor": cursor, "limit": limit + 1},
        )
        return list(rows.mappings())
