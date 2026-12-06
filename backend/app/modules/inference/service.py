"""Model runs: create, retry, cancel, read (DATA_FLOW.md §3-5, D-027).

**Create** (one transaction, no network): check the permission and the
``Idempotency-Key``; lock the inspection, which must be ``open`` (D-024; a
trigger checks it too); freeze the eligible media (uploaded images whose
rendition succeeded) with their exact rendition key, SHA-256, size and
preprocessing version; split them into chunks of ``INFERENCE_CHUNK_SIZE``,
each with its fingerprint; queue one ``inference_chunk`` job per chunk; audit.
If anything fails, nothing is left behind.

**Retry** makes a new run (``retry_of_model_run_id``) over the media whose
input failed or was cancelled and which are still eligible. Terminal runs
never reopen.

**Cancel** stops the chunks whose jobs are still queued; chunks already with
the inference service finish and their results are kept.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import idempotency
from app.core.audit import record_audit
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError, Conflict, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.pagination import Page, page
from app.core.storage import ObjectMissing, ObjectStorage
from app.core.tenancy import TenantContext, tenant_session
from app.modules.identity.permissions import Permission, authorize
from app.modules.inference import catalog, state
from app.modules.inference import repository as repo
from app.modules.inference.contract import CONTRACT_VERSION, FrozenMedia, fingerprint
from app.modules.inference.schemas import (
    MaskOut,
    ModelOut,
    ModelProvenance,
    ModelRunCreate,
    ModelRunInputOut,
    ModelRunOut,
    PredictionOut,
    Progress,
    RenditionOut,
    ReviewSummary,
    RunError,
    TaxonomyOut,
)
from app.modules.inspections import repository as inspections_repo
from app.modules.jobs import service as jobs
from app.modules.jobs.kinds import JobKind

log = get_logger("app.inference")


class ModelRunFinished(Conflict):
    code = "model_run_finished"


class ModelRunNotFinished(Conflict):
    code = "model_run_not_finished"


class NothingToRetry(Conflict):
    code = "nothing_to_retry"


class InspectionNotOpen(Conflict):
    code = "inspection_not_open"


class NoEligibleMedia(ValidationFailed):
    code = "no_eligible_media"


def _invalid(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(errors=[{"field": field, "message": message}])


_MAX_MASK_BYTES = 16 * 1024 * 1024


class ModelRunService:
    def __init__(self, db: Database, settings: Settings, storage: ObjectStorage | None) -> None:
        self.db = db
        self.settings = settings
        self.storage = storage

    # ------------------------------------------------------------- create

    async def create(
        self,
        ctx: TenantContext,
        body: ModelRunCreate,
        *,
        idempotency_key: str | None,
        path: str,
        rid: str | None = None,
    ) -> ModelRunOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        key = idempotency.validate_key(idempotency_key)
        digest = idempotency.request_hash("POST", path, body.model_dump(mode="json"))
        async with tenant_session(self.db, ctx) as s:
            stored = await idempotency.begin(s, ctx, key, digest)
            if stored is not None:
                run_id = uuid.UUID(stored["model_run_id"])
            else:
                inspection = await self._open_inspection(s, ctx, body.inspection_id)
                spec = self._spec(inspection["context"])
                tasks = self._tasks(spec, body.tasks)
                media = await self._eligible(s, ctx, body.inspection_id, body.media_asset_ids)
                run_id = await self._create_run(s, ctx, inspection, spec, tasks, media, None, rid)
                await idempotency.finish(s, ctx, key, 202, {"model_run_id": str(run_id)})
            return await self._out(s, ctx, run_id)

    async def retry(
        self,
        ctx: TenantContext,
        run_id: uuid.UUID,
        *,
        idempotency_key: str | None,
        path: str,
        rid: str | None = None,
    ) -> ModelRunOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        key = idempotency.validate_key(idempotency_key)
        digest = idempotency.request_hash("POST", path, {})
        async with tenant_session(self.db, ctx) as s:
            stored = await idempotency.begin(s, ctx, key, digest)
            if stored is not None:
                return await self._out(s, ctx, uuid.UUID(stored["model_run_id"]))
            original = await self._run(s, ctx, run_id, repair=True)
            if original["status"] not in repo.FINAL_RUN:
                raise ModelRunNotFinished("The model run has not finished yet.")
            candidates = await repo.retryable_media(s, ctx.org_id, run_id)
            if not candidates:
                raise NothingToRetry("No input of this run failed or was cancelled.")
            inspection = await self._open_inspection(s, ctx, original["inspection_id"])
            media = await repo.eligible_media(s, ctx.org_id, original["inspection_id"], candidates)
            if not media:
                raise NothingToRetry("None of the failed or cancelled media can be used now.")
            spec = self._spec(inspection["context"])
            tasks = [t for t in spec.tasks if t in original["tasks"]]
            new_id = await self._create_run(s, ctx, inspection, spec, tasks, media, run_id, rid)
            await idempotency.finish(s, ctx, key, 202, {"model_run_id": str(new_id)})
            return await self._out(s, ctx, new_id)

    async def _open_inspection(
        self, s: AsyncSession, ctx: TenantContext, inspection_id: uuid.UUID
    ) -> RowMapping:
        inspection = await inspections_repo.lock_open_inspection(s, ctx.org_id, inspection_id)
        if inspection is None:
            raise NotFound("Inspection not found.")
        if inspection["status"] != "open":
            raise InspectionNotOpen(f"A {inspection['status']} inspection accepts no model runs.")
        return inspection

    def _spec(self, inspection_context: str) -> catalog.ContextSpec:
        spec = catalog.for_adapter(inspection_context, self.settings.inference_adapter)
        if spec is None:
            raise _invalid("inspection_id", "no model is available for this kind of inspection")
        return spec

    @property
    def _source(self) -> str:
        return "live" if self.settings.inference_adapter == "http" else "mock"

    @staticmethod
    def _tasks(spec: catalog.ContextSpec, requested: Sequence[str] | None) -> list[str]:
        if requested is None:
            return list(spec.tasks)
        unknown = [t for t in requested if t not in spec.tasks]
        if unknown:
            raise _invalid("tasks", f"not available for {spec.context}: {', '.join(unknown)}")
        return [t for t in spec.tasks if t in requested]

    async def _eligible(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        inspection_id: uuid.UUID,
        requested: Sequence[uuid.UUID] | None,
    ) -> list[RowMapping]:
        limit = self.settings.inference_max_media_per_run
        rows = await repo.eligible_media(s, ctx.org_id, inspection_id, requested)
        if requested is not None:
            found = {r["id"]: r for r in rows}
            errors = [
                {
                    "field": f"media_asset_ids[{i}]",
                    "message": "not an uploaded image of this inspection with a ready rendition",
                }
                for i, media_id in enumerate(requested)
                if media_id not in found
            ]
            if errors:
                raise ValidationFailed(errors=errors)
            rows = [found[m] for m in requested]  # the order asked for
        if not rows:
            raise NoEligibleMedia(
                "The inspection has no uploaded images with a ready rendition.",
                errors=[{"field": "media_asset_ids", "message": "no eligible media"}],
            )
        if len(rows) > limit:
            raise _invalid("media_asset_ids", f"at most {limit} media per model run")
        return rows

    async def _create_run(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        inspection: RowMapping,
        spec: catalog.ContextSpec,
        tasks: Sequence[str],
        media: list[RowMapping],
        retry_of: uuid.UUID | None,
        rid: str | None,
    ) -> uuid.UUID:
        run_id = uuid.uuid7()
        options: dict[str, Any] = {"min_confidence": self.settings.inference_min_confidence}
        await repo.insert_run(
            s,
            {
                "id": run_id,
                "org": ctx.org_id,
                "inspection_id": inspection["id"],
                "context": spec.context,
                "tasks": list(tasks),
                "options": options,
                "retry_of": retry_of,
                "adapter": self.settings.inference_adapter,
                "source": self._source,
                "contract_version": CONTRACT_VERSION,
                "model_name": spec.model.name,
                "model_version": spec.model.version,
                "taxonomy_id": spec.taxonomy_id,
                "taxonomy_version": spec.taxonomy_version,
                "input_count": len(media),
                "requested_by": ctx.user_id,
            },
        )
        size = self.settings.inference_chunk_size
        batches = [media[i : i + size] for i in range(0, len(media), size)]
        for sequence_no, batch in enumerate(batches, start=1):
            chunk_id = uuid.uuid7()
            chunk_fingerprint = fingerprint(
                contract_version=CONTRACT_VERSION,
                context=spec.context,
                tasks=tasks,
                options=options,
                model=spec.model,
                media=[
                    FrozenMedia(
                        m["id"],
                        bytes(m["rendition_sha256"]),
                        m["rendition_width"],
                        m["rendition_height"],
                    )
                    for m in batch
                ],
            )
            await repo.insert_chunk(s, ctx.org_id, chunk_id, run_id, sequence_no, chunk_fingerprint)
            await repo.insert_inputs(
                s,
                [
                    {
                        "id": uuid.uuid7(),
                        "org": ctx.org_id,
                        "run": run_id,
                        "chunk": chunk_id,
                        "inspection": inspection["id"],
                        "media": m["id"],
                        "ordinal": ordinal,
                        "rendition_key": m["rendition_key"],
                        "sha256": bytes(m["rendition_sha256"]),
                        "width": m["rendition_width"],
                        "height": m["rendition_height"],
                        "preprocessing_version": m["rendition_version"],
                    }
                    for ordinal, m in enumerate(batch)
                ],
            )
            await jobs.enqueue(
                s,
                ctx.org_id,
                JobKind.INFERENCE_CHUNK,
                model_run_chunk_id=chunk_id,
                max_attempts=self.settings.job_max_attempts,
            )
        await record_audit(
            s,
            ctx,
            action="model_run.created",
            entity_type="model_run",
            entity_id=run_id,
            changes={
                "inspection_id": inspection["id"],
                "context": spec.context,
                "tasks": list(tasks),
                "inputs": len(media),
                "chunks": len(batches),
                "source": self._source,
                "retry_of_model_run_id": retry_of,
            },
            request_id=rid,
        )
        log.info(
            "model_run.created",
            model_run_id=str(run_id),
            inputs=len(media),
            chunks=len(batches),
            retry_of=str(retry_of) if retry_of else None,
        )
        return run_id

    # ------------------------------------------------------------- cancel

    async def cancel(self, ctx: TenantContext, run_id: uuid.UUID, rid: str | None) -> ModelRunOut:
        authorize(ctx, Permission.INSPECTION_WRITE)
        async with tenant_session(self.db, ctx) as s:
            run = await self._run(s, ctx, run_id, repair=True)
            if run["status"] in repo.FINAL_RUN:
                if run["cancel_requested_at"] is None:
                    raise ModelRunFinished(f"The model run has already {run['status']}.")
                return await self._out(s, ctx, run_id)  # a repeated cancel
            # Lock order job -> chunk -> run (state.py): jobs first, then the run.
            stopped = await state.cancel_queued(s, ctx, run_id)
            await repo.get_run(s, ctx.org_id, run_id, lock=True)
            if await repo.request_cancel(s, ctx.org_id, run_id):
                await record_audit(
                    s,
                    ctx,
                    action="model_run.cancel_requested",
                    entity_type="model_run",
                    entity_id=run_id,
                    changes={"cancelled_chunks": stopped},
                    request_id=rid,
                )
                log.info("model_run.cancel_requested", model_run_id=str(run_id), chunks=stopped)
            await state.rollup(s, ctx, run_id, request_id=rid)
            return await self._out(s, ctx, run_id)

    async def reconcile(self, ctx: TenantContext, run_id: uuid.UUID) -> ModelRunOut:
        """Explicit repair: a job the claim function failed by itself (lease expired
        on its last attempt) cannot update its chunk, so a run can look stuck
        ``running``. Idempotent; terminal runs are unchanged."""
        authorize(ctx, Permission.INSPECTION_WRITE)
        async with tenant_session(self.db, ctx) as s:
            await self._run(s, ctx, run_id, repair=True)
            return await self._out(s, ctx, run_id)

    # -------------------------------------------------------------- reads

    async def get(self, ctx: TenantContext, run_id: uuid.UUID) -> ModelRunOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            await self._run(s, ctx, run_id)
            return await self._out(s, ctx, run_id)

    async def list_runs(
        self,
        ctx: TenantContext,
        *,
        inspection_id: uuid.UUID | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[ModelRunOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            rows = await repo.list_runs(
                s, ctx.org_id, inspection_id=inspection_id, cursor=cursor, limit=limit
            )
            counts = await repo.input_counts(s, ctx.org_id, [r["id"] for r in rows])
        return page(rows, limit, lambda r: _run_out(r, counts.get(r["id"], {})), lambda r: r["id"])

    async def inputs(
        self, ctx: TenantContext, run_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
    ) -> Page[ModelRunInputOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            await self._run(s, ctx, run_id)
            rows = await repo.list_inputs(s, ctx.org_id, run_id, cursor=cursor, limit=limit)
        return page(rows, limit, _input_out, lambda r: r["id"])

    async def predictions(
        self,
        ctx: TenantContext,
        run_id: uuid.UUID,
        *,
        media_id: uuid.UUID | None,
        type_: str | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[PredictionOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            await self._run(s, ctx, run_id)
            rows = await repo.list_predictions(
                s, ctx.org_id, run_id, media_id=media_id, type_=type_, cursor=cursor, limit=limit
            )
        return page(rows, limit, self.prediction_out, lambda r: r["id"])

    async def prediction(self, ctx: TenantContext, prediction_id: uuid.UUID) -> PredictionOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_prediction(s, ctx.org_id, prediction_id)
        if row is None:
            raise NotFound("Prediction not found.")
        return self.prediction_out(row)

    async def prediction_mask(self, ctx: TenantContext, prediction_id: uuid.UUID) -> bytes:
        """Retrieve a prediction's stored PNG mask via tenant-scoped RLS and storage."""
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            row = await repo.get_prediction(s, ctx.org_id, prediction_id)
        if row is None:
            raise NotFound("Prediction not found.")
        payload: dict[str, Any] = row["payload"] or {}
        mask = payload.get("mask")
        key = mask.get("key") if isinstance(mask, dict) else None
        if not key or self.storage is None:
            raise NotFound("Mask not found.")
        try:
            data = await self.storage.get_bytes(str(key), _MAX_MASK_BYTES)
        except ObjectMissing:
            raise NotFound("Mask not found.") from None
        if len(data) > _MAX_MASK_BYTES:
            raise AppError("Stored mask exceeds size limit.")
        return data

    async def _run(
        self, s: AsyncSession, ctx: TenantContext, run_id: uuid.UUID, *, repair: bool = False
    ) -> RowMapping:
        """The run. Reads never write: only ``repair=True`` (cancel, retry and the
        explicit reconcile operation) brings chunks in line with their jobs."""
        run = await repo.get_run(s, ctx.org_id, run_id)
        if run is None:
            raise NotFound("Model run not found.")
        if repair and run["status"] not in repo.FINAL_RUN:
            await state.reconcile(s, ctx, run_id)
            run = await repo.get_run(s, ctx.org_id, run_id)
            assert run is not None
        return run

    async def _out(self, s: AsyncSession, ctx: TenantContext, run_id: uuid.UUID) -> ModelRunOut:
        run = await repo.get_run(s, ctx.org_id, run_id)
        assert run is not None
        counts = (await repo.input_counts(s, ctx.org_id, [run_id])).get(run_id, {})
        return _run_out(run, counts)

    def prediction_out(self, row: RowMapping) -> PredictionOut:
        payload: dict[str, Any] = row["payload"]
        mask = payload.get("mask")
        review = None
        if row["review_id"] is not None:
            review = ReviewSummary(
                id=row["review_id"],
                decision=row["review_decision"],
                corrected_label=row["review_label"],
                corrected_payload=row["review_payload"],
                reviewer_id=row["review_reviewer_id"],
                created_at=row["review_created_at"],
            )
        return PredictionOut(
            id=row["id"],
            model_run_id=row["model_run_id"],
            media_asset_id=row["media_asset_id"],
            type=row["type"],
            label=row["label_code"],
            confidence=float(row["confidence"]) if row["confidence"] is not None else None,
            bbox=payload.get("bbox"),
            area_fraction=payload.get("area_fraction"),
            polygons=payload.get("polygons"),
            mask=(
                MaskOut(
                    format="png",
                    width=mask["width"],
                    height=mask["height"],
                    pixel_count=mask.get("pixel_count"),
                    extent=mask.get("extent"),
                    url=self.storage.presign_get(
                        mask["key"], self.settings.media_download_url_ttl_s
                    )
                    if self.storage is not None
                    else None,
                )
                if mask
                else None
            ),
            composition=(
                {"basis": payload["basis"], "components": payload["components"]}
                if row["type"] == "composition"
                else None
            ),
            taxonomy=TaxonomyOut(id=row["taxonomy_id"], version=row["taxonomy_version"]),
            model=ModelOut(name=row["model_name"], version=row["model_version"]),
            contract_version=row["contract_version"],
            source=row["source"],
            created_at=row["created_at"],
            review_status=row["review_decision"] or "unreviewed",
            current_review=review,
        )


def _run_out(run: RowMapping, counts: dict[str, int]) -> ModelRunOut:
    return ModelRunOut(
        id=run["id"],
        inspection_id=run["inspection_id"],
        context=run["context"],
        status=run["status"],
        tasks=list(run["tasks"]),
        source=run["source"],
        adapter=run["adapter"],
        progress=Progress(
            succeeded=counts.get("succeeded", 0),
            failed=counts.get("failed", 0),
            cancelled=counts.get("cancelled", 0),
            pending=counts.get("pending", 0),
            total=sum(counts.values()),
        ),
        model=ModelProvenance(
            name=run["model_name"],
            version=run["model_version"],
            taxonomy_id=run["taxonomy_id"],
            taxonomy_version=run["taxonomy_version"],
            contract_version=run["contract_version"],
        ),
        error=RunError(code=run["error_code"]) if run["error_code"] else None,
        cancel_requested_at=run["cancel_requested_at"],
        retry_of_model_run_id=run["retry_of_model_run_id"],
        requested_by=run["requested_by"],
        queued_at=run["queued_at"],
        started_at=run["started_at"],
        finished_at=run["finished_at"],
    )


def _input_out(row: RowMapping) -> ModelRunInputOut:
    return ModelRunInputOut(
        id=row["id"],
        media_asset_id=row["media_asset_id"],
        status=row["status"],
        error_code=row["error_code"],
        error_retryable=row["error_retryable"],
        prediction_count=row["prediction_count"],
        rendition=RenditionOut(
            sha256=bytes(row["rendition_sha256"]).hex(),
            width=row["rendition_width"],
            height=row["rendition_height"],
            preprocessing_version=row["preprocessing_version"],
        ),
        finished_at=row["finished_at"],
    )
