"""The ``inference_chunk`` job handler (DATA_FLOW.md §5-6, D-020, D-027).

One execution of one chunk:

1. **Start** (short fenced transaction, ``jobs.fenced``): lock the chunk. A
   final chunk needs nothing. If the run's cancellation was requested and
   the request was never recorded as submitted, cancel the chunk and stop.
   Otherwise mark the chunk ``in_progress`` (and the run ``running``) and read
   the frozen inputs.
2. **No transaction:** sign fresh rendition URLs, rebuild the request and
   check that its fingerprint still equals the stored one (a difference is a
   bug: ``fingerprint_drift``, not retried). Submit with the chunk id as
   ``request_id``.
3. **Record the submission** (fenced; ``submitted_at``, once). A crash
   between 2 and 3 is harmless: the next attempt submits the same id and
   fingerprint again and the service returns the existing request.
4. **No transaction:** poll by ``request_id`` until the result is final (or
   retry later), normalise it, and write the raw result and the PNG masks
   under ``.../executions/{execution_id}/``.
5. **Apply** (the worker's fenced finish): insert predictions (insert-once),
   finish the pending inputs, complete the chunk with
   ``finalized_execution_id`` and recalculate the run. A chunk that is
   already final is left alone, so a repeated delivery writes nothing.

Whole-request failures retry at the job level (``inference_unavailable``,
``inference_pending``, ``storage_unavailable``); a refused fingerprint, an
expired result or an unusable result fail the chunk at once. When the job
fails for good, ``on_failed`` fails the chunk and its pending inputs in the
same transaction. Per-item errors only fail their own input.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import Database
from app.core.logging import get_logger
from app.core.storage import ObjectStorage, StorageError
from app.modules.inference import catalog, state
from app.modules.inference import repository as repo
from app.modules.inference.client import InferenceClient, InferenceError, InferenceNotFound
from app.modules.inference.contract import (
    FINAL,
    FrozenMedia,
    InferenceRequest,
    InferenceResult,
    MediaRef,
    ModelSelector,
    Submission,
    fingerprint,
)
from app.modules.inference.normalise import InputRef, InvalidResult, Normalised, normalise
from app.modules.jobs import service as jobs
from app.modules.jobs.errors import PermanentJobError, RetryableJobError
from app.modules.jobs.service import Apply, Claim, Fence

log = get_logger("app.inference")


def execution_prefix(
    org: uuid.UUID, run_id: uuid.UUID, chunk_id: uuid.UUID, execution_id: uuid.UUID
) -> str:
    return f"orgs/{org}/model-runs/{run_id}/chunks/{chunk_id}/executions/{execution_id}/"


@dataclass(frozen=True, slots=True)
class _Plan:
    run: RowMapping
    chunk: RowMapping
    inputs: list[RowMapping]


def _chunk_id(c: Claim) -> uuid.UUID:
    assert c.model_run_chunk_id is not None, "inference jobs always target a chunk"
    return c.model_run_chunk_id


class InferenceChunkHandler:
    def __init__(
        self, db: Database, storage: ObjectStorage, settings: Settings, client: InferenceClient
    ) -> None:
        self.db = db
        self.storage = storage
        self.settings = settings
        self.client = client
        # Test seam: runs after the request was accepted and before the
        # submission is recorded (simulates a crash in between).
        self.after_submit: Callable[[Claim], Awaitable[None]] | None = None

    # ------------------------------------------------------------------ run

    async def run(self, c: Claim) -> Apply | None:
        chunk_id = _chunk_id(c)
        fence, plan = await jobs.fenced(self.db, c, lambda s: self._start(s, c, chunk_id))
        if fence is Fence.NOT_CURRENT or plan is None:
            return None

        request = self._request(c, plan)
        submission = await self._call(self.client.submit(request))
        if self.after_submit is not None:
            await self.after_submit(c)
        if plan.chunk["submitted_at"] is None:
            fence, _ = await jobs.fenced(
                self.db, c, lambda s: repo.mark_submitted(s, c.org_id, chunk_id)
            )
            if fence is Fence.NOT_CURRENT:
                return None
        result = await self._await_result(request, submission)

        spec = catalog.for_context(plan.run["context"], plan.run["source"])
        if spec is None or plan.run["context"] != "incoming_load_materials":
            raise PermanentJobError("unknown_inference_context")
        answered = (result.model.name, result.model.version)
        if answered != (plan.run["model_name"], plan.run["model_version"]):
            raise PermanentJobError("inference_model_mismatch")
        prefix = execution_prefix(c.org_id, plan.run["id"], chunk_id, c.execution_id)
        inputs = [
            InputRef(i["id"], i["media_asset_id"], i["rendition_width"], i["rendition_height"])
            for i in plan.inputs
        ]
        try:
            normalised = normalise(
                result,
                request_id=chunk_id,
                inputs=inputs,
                tasks=plan.run["tasks"],
                spec=spec,
                mask_prefix=prefix,
            )
        except InvalidResult as exc:
            raise PermanentJobError(InvalidResult.code, str(exc)[:200]) from None
        raw_key = prefix + "raw_result.json"
        await self._store(raw_key, result, normalised)
        return self._apply(c, plan, normalised, result, raw_key)

    async def on_failed(self, claim: Claim, s: AsyncSession, error_code: str) -> None:
        await state.fail_chunk(s, claim.ctx, _chunk_id(claim), error_code)

    # ------------------------------------------------------------ the steps

    async def _start(self, s: AsyncSession, c: Claim, chunk_id: uuid.UUID) -> _Plan | None:
        chunk = await repo.get_chunk(s, c.org_id, chunk_id, lock=True)
        if chunk is None or chunk["status"] in repo.FINAL_CHUNK:
            return None
        run = await repo.get_run(s, c.org_id, chunk["model_run_id"])
        assert run is not None
        if run["cancel_requested_at"] is not None and chunk["submitted_at"] is None:
            # Never sent (as far as we recorded): nothing to wait for.
            await state.cancel_chunk(s, c.ctx, chunk_id)
            log.info("model_run_chunk.cancelled", chunk_id=str(chunk_id), job_id=str(c.job_id))
            return None
        await repo.start_chunk(s, c.org_id, chunk_id)
        await state.rollup(s, c.ctx, run["id"])  # queued -> running
        inputs = await repo.chunk_inputs(s, c.org_id, chunk_id)
        return _Plan(run=run, chunk=chunk, inputs=inputs)

    def _request(self, c: Claim, plan: _Plan) -> InferenceRequest:
        run = plan.run
        # A run is answered only by the adapter it was created for, so mock
        # output can never be stored as live, or the reverse.
        if run["adapter"] != self.client.adapter:
            raise PermanentJobError("inference_adapter_changed")
        model = ModelSelector(name=run["model_name"], version=run["model_version"])
        ttl = self.settings.inference_media_url_ttl_s
        expires = datetime.now(UTC) + timedelta(seconds=ttl)
        media = [
            MediaRef(
                media_id=i["media_asset_id"],
                url=self.storage.presign_get_for_service(i["rendition_key"], ttl),
                url_expires_at=expires,
                width=i["rendition_width"],
                height=i["rendition_height"],
                sha256=bytes(i["rendition_sha256"]).hex(),
            )
            for i in plan.inputs
        ]
        computed = fingerprint(
            contract_version=run["contract_version"],
            context=run["context"],
            tasks=run["tasks"],
            options=run["options"],
            model=model,
            media=[
                FrozenMedia(
                    i["media_asset_id"],
                    bytes(i["rendition_sha256"]),
                    i["rendition_width"],
                    i["rendition_height"],
                )
                for i in plan.inputs
            ],
        )
        if computed != plan.chunk["request_fingerprint"]:
            raise PermanentJobError("fingerprint_drift")
        return InferenceRequest(
            contract_version=run["contract_version"],
            request_id=plan.chunk["id"],
            request_fingerprint=computed,
            attempt_id=c.execution_id,
            context=run["context"],
            tasks=run["tasks"],
            model=model,
            media=media,
            options=run["options"],
        )

    async def _call(self, call: Awaitable[Submission]) -> Submission:
        try:
            return await call
        except InferenceError as exc:
            if exc.retryable:
                raise RetryableJobError(exc.code) from None
            raise PermanentJobError(exc.code) from None

    async def _await_result(
        self, request: InferenceRequest, submission: Submission
    ) -> InferenceResult:
        deadline = time.monotonic() + self.settings.inference_poll_timeout_s
        while submission.status not in FINAL:
            if time.monotonic() >= deadline:
                raise RetryableJobError("inference_pending")
            await asyncio.sleep(self.settings.inference_poll_interval_s)
            try:
                submission = await self._call(self.client.get(request.request_id))
            except PermanentJobError as exc:
                if exc.code != InferenceNotFound.code:
                    raise
                # The service lost (or never kept) the request: submit it again.
                submission = await self._call(self.client.submit(request))
        assert submission.result is not None
        return submission.result

    async def _store(self, raw_key: str, result: InferenceResult, normalised: Normalised) -> None:
        raw = json.dumps(result.model_dump(mode="json"), separators=(",", ":")).encode()
        try:
            for key, png in normalised.masks.items():
                await self.storage.put_bytes(key, png, "image/png")
            await self.storage.put_bytes(raw_key, raw, "application/json")
        except StorageError as exc:
            raise RetryableJobError("storage_unavailable", str(exc)[:100] or None) from None

    def _apply(
        self,
        c: Claim,
        plan: _Plan,
        normalised: Normalised,
        result: InferenceResult,
        raw_key: str,
    ) -> Apply:
        chunk_id = _chunk_id(c)
        provenance = {
            "taxonomy_id": result.taxonomy.id,
            "taxonomy_version": result.taxonomy.version,
            "contract_version": result.contract_version,
            "model_name": result.model.name,
            "model_version": result.model.version,
        }

        async def apply(s: AsyncSession) -> None:
            chunk = await repo.get_chunk(s, c.org_id, chunk_id, lock=True)
            if chunk is None or chunk["status"] in repo.FINAL_CHUNK:
                log.info("model_run_chunk.duplicate_result_ignored", chunk_id=str(chunk_id))
                return
            inserted = 0
            for outcome in normalised.outcomes:
                inserted += await repo.insert_predictions(
                    s, c.org_id, plan.run, chunk_id, c.execution_id, provenance, outcome.predictions
                )
                await repo.finish_input(
                    s,
                    c.org_id,
                    outcome.input_id,
                    outcome.status,
                    outcome.error_code,
                    outcome.retryable,
                )
            await repo.complete_chunk(s, c.org_id, chunk_id, c.execution_id, raw_key)
            status = await state.rollup(s, c.ctx, plan.run["id"])
            counts: dict[str, Any] = {
                "predictions": inserted,
                "failed_inputs": sum(o.status == "failed" for o in normalised.outcomes),
            }
            log.info(
                "model_run_chunk.completed",
                chunk_id=str(chunk_id),
                execution_id=str(c.execution_id),
                run_status=status,
                **counts,
            )

        return apply
