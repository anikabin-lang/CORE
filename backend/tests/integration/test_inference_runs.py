"""Model runs end to end against PostgreSQL and SeaweedFS (Task 08).

Real uploads and renditions feed the mock inference service through signed
URLs. Everything here is MOCK inference (D-027): fixtures, never image analysis.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.errors import Conflict, ValidationFailed
from app.core.tenancy import tenant_session
from app.modules.inference.contract import InferenceRequest, Submission
from app.modules.inference.mock import MockInferenceClient
from app.modules.inference.schemas import ModelRunCreate
from app.modules.inspections.schemas import InspectionStatusUpdate
from app.modules.inspections.service import InspectionsService
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Claim, Outcome
from tests.integration.inferencekit import (
    Rig,
    chunks_of,
    inputs_of,
    predictions_of,
    rows,
    run_status,
)
from tests.integration.jobkit import expire_lease, make_due
from tests.integration.mediakit import Tenant


async def _setup(
    rig: Rig, two_orgs: tuple[Tenant, Tenant], count: int = 3
) -> tuple[Tenant, uuid.UUID, list[uuid.UUID]]:
    t, _ = two_orgs
    insp = t.domain.load_inspection
    media = await rig.images(t, count, insp)
    return t, insp, media


# ------------------------------------------------------------------- creation


async def test_create_freezes_membership_and_enqueues_jobs(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, media = await _setup(rig, two_orgs)
    run = await rig.start(t, insp)
    assert run.status == "queued"
    assert run.source == "mock"
    assert run.adapter == "mock"
    assert run.progress.total == 3
    chunks = await chunks_of(rig.db, t.org.id, run.id)
    assert len(chunks) == 2  # chunk size 2
    assert {c.job_status for c in chunks} == {"queued"}
    inputs = await inputs_of(rig.db, t.org.id, run.id)
    assert {i.media_asset_id for i in inputs} == set(media)
    for i in inputs:
        assert len(bytes(i.rendition_sha256)) == 32
        assert i.rendition_width > 0
        assert i.rendition_height > 0
        assert i.preprocessing_version == "core-preview-1"
    assert all(len(c.request_fingerprint) == 64 for c in chunks)


async def test_create_is_idempotent_and_rejects_a_different_body(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    first = await rig.start(t, insp, key="k-1")
    again = await rig.start(t, insp, key="k-1")
    assert again.id == first.id
    with pytest.raises(Conflict):
        await rig.start(t, insp, key="k-1", tasks=["composition"])
    (count,) = await rows(
        rig.db,
        t.org.id,
        "SELECT count(*) AS n FROM core.model_run WHERE inspection_id = :i",
        i=insp,
    )
    assert count.n == 1


async def test_failed_creation_leaves_nothing(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, insp, media = await _setup(rig, two_orgs, 2)
    with pytest.raises(ValidationFailed):
        await rig.start(t, insp, [media[0], uuid.uuid4()])
    with pytest.raises(ValidationFailed):
        await rig.start(t, insp, media, tasks=["instance"])  # not a task of this context
    (n,) = await rows(rig.db, t.org.id, "SELECT count(*) AS n FROM core.model_run")
    assert n.n == 0
    (j,) = await rows(
        rig.db, t.org.id, "SELECT count(*) AS n FROM core.job WHERE kind = 'inference_chunk'"
    )
    assert j.n == 0


async def test_closed_inspection_refuses_new_runs(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 1)
    await InspectionsService(rig.db).change_status(
        t.ctx, insp, InspectionStatusUpdate(status="completed"), None
    )
    with pytest.raises(Conflict) as err:
        await rig.start(t, insp)
    assert "inspection" in str(err.value).lower()


async def test_database_refuses_a_run_on_a_closed_inspection(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 1)
    run = await rig.start(t, insp)
    await InspectionsService(rig.db).change_status(
        t.ctx, insp, InspectionStatusUpdate(status="completed"), None
    )
    with pytest.raises(DBAPIError):
        async with tenant_session(rig.db, t.ctx) as s:
            await s.execute(
                text(
                    "INSERT INTO core.model_run (organization_id, inspection_id, context, tasks, "
                    "adapter, source, input_count, requested_by, model_name, model_version, "
                    "taxonomy_id, taxonomy_version, contract_version, options) "
                    "SELECT organization_id, inspection_id, context, tasks, adapter, source, "
                    "input_count, requested_by, model_name, model_version, taxonomy_id, "
                    "taxonomy_version, contract_version, options "
                    "FROM core.model_run WHERE id = :id"
                ),
                {"id": run.id},
            )


# ----------------------------------------------------------------- happy path


async def test_run_produces_mock_predictions_and_masks(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, media = await _setup(rig, two_orgs)
    run = await rig.start(t, insp)
    outcomes = await rig.run_all()
    assert outcomes == [Outcome.SUCCEEDED, Outcome.SUCCEEDED]
    assert await run_status(rig.db, t.org.id, run.id) == "succeeded"
    preds = await predictions_of(rig.db, t.org.id, run.id)
    assert preds
    assert {p.source for p in preds} == {"mock"}
    assert {p.media_asset_id for p in preds} == set(media)
    for chunk in await chunks_of(rig.db, t.org.id, run.id):
        assert chunk.status == "completed"
        assert f"/executions/{chunk.finalized_execution_id}/" in chunk.raw_result_key
    regions = [p for p in preds if p.type == "region"]
    assert regions
    mask = regions[0].payload["mask"]
    data = await rig.storage.get_bytes(mask["key"], 10_000_000)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    # no duplicate inference per media
    assert max(rig.client.inferences.values()) <= 2
    assert sum(rig.client.inferences.values()) == 3


async def test_pre_demolition_run_makes_instances(
    rig: Rig, two_orgs: tuple[Tenant, Tenant], monkeypatch: pytest.MonkeyPatch
) -> None:
    # MockInferenceClient picks a fixture by hashing media_id (mod 3); sample 2 in
    # pre_demolition_components.json is intentionally empty. Pick real UUIDv7s whose
    # hashes select samples 0 and 1 so the assertion is deterministic.
    real_uuid7 = uuid.uuid7

    def _non_empty_media_uuid7() -> uuid.UUID:
        while True:
            candidate = real_uuid7()
            if int.from_bytes(hashlib.sha256(candidate.bytes).digest()[:4]) % 3 != 2:
                return candidate

    monkeypatch.setattr(uuid, "uuid7", _non_empty_media_uuid7)

    t, _ = two_orgs
    insp = t.domain.survey_inspection
    await rig.images(t, 2, insp)
    run = await rig.start(t, insp)
    await rig.run_all()
    assert await run_status(rig.db, t.org.id, run.id) == "succeeded"
    preds = await predictions_of(rig.db, t.org.id, run.id)
    assert preds
    assert {p.type for p in preds} == {"instance"}
    assert all(p.label_code for p in preds)


async def test_sync_mode_gives_the_same_outcome(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    rig.client.async_mode = False
    run = await rig.start(t, insp)
    await rig.run_all()
    assert await run_status(rig.db, t.org.id, run.id) == "succeeded"
    assert rig.client.gets == 0


# --------------------------------------------------- replay, crash, fingerprint


async def test_crash_after_submit_does_not_repeat_inference(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)

    async def crash(_c: object) -> None:
        raise RuntimeError("worker died after submit")

    rig.handler.after_submit = crash
    assert (await rig.run_once()) is Outcome.RESCHEDULED
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    assert chunk.submitted_at is None
    rig.handler.after_submit = None
    await make_due(rig.db, t.org.id, chunk.job_id)
    assert (await rig.run_once()) is Outcome.SUCCEEDED
    assert await run_status(rig.db, t.org.id, run.id) == "succeeded"
    assert rig.client.posts == 2  # the same request id was sent twice
    assert set(rig.client.inferences.values()) == {2}  # but inferred once (2 media)


async def test_refreshed_urls_keep_the_same_fingerprint(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    seen: list[tuple[str, frozenset[str]]] = []
    original = rig.client.submit

    async def spy(request: InferenceRequest) -> Submission:
        seen.append((request.request_fingerprint, frozenset(str(m.url) for m in request.media)))
        return await original(request)

    rig.client.submit = spy  # type: ignore[method-assign]

    async def crash(_c: object) -> None:
        raise RuntimeError("boom")

    rig.handler.after_submit = crash
    await rig.run_once()
    rig.handler.after_submit = None
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    await make_due(rig.db, t.org.id, chunk.job_id)
    await asyncio.sleep(1.2)  # signatures carry whole-second timestamps
    await rig.run_once()
    assert len(seen) == 2
    assert seen[0][0] == seen[1][0] == chunk.request_fingerprint
    assert seen[0][1] != seen[1][1]  # new signatures


async def test_fingerprint_mismatch_is_permanent(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    # The service already knows this id for other content.

    original = rig.client.submit
    stored: list[InferenceRequest] = []

    async def first(request: InferenceRequest) -> Submission:
        stored.append(request)
        other = request.model_copy(update={"options": {"min_confidence": 0.9}})
        other = other.model_copy(
            update={
                "request_fingerprint": __import__(
                    "app.modules.inference.contract", fromlist=["x"]
                ).request_fingerprint(other)
            }
        )
        await original(other)
        return await original(request)

    rig.client.submit = first  # type: ignore[method-assign]
    assert (await rig.run_once()) is Outcome.FAILED
    assert await run_status(rig.db, t.org.id, run.id) == "failed"
    (after,) = await chunks_of(rig.db, t.org.id, run.id)
    assert after.error_code == "request_fingerprint_mismatch"
    assert after.id == chunk.id


# ------------------------------------------------------------- partial success


async def test_item_error_fails_only_that_input(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, insp, media = await _setup(rig, two_orgs, 2)
    rig.client.item_errors[media[0]] = ("unreadable_image", False)
    run = await rig.start(t, insp)
    assert (await rig.run_all()) == [Outcome.SUCCEEDED]
    assert await run_status(rig.db, t.org.id, run.id) == "partially_succeeded"
    by_media = {i.media_asset_id: i for i in await inputs_of(rig.db, t.org.id, run.id)}
    assert by_media[media[0]].status == "failed"
    assert by_media[media[0]].error_code == "unreadable_image"
    assert by_media[media[1]].status == "succeeded"
    preds = await predictions_of(rig.db, t.org.id, run.id)
    assert {p.media_asset_id for p in preds} == {media[1]}


async def test_integrity_mismatch_is_a_permanent_item_failure(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, media = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    (victim,) = [
        i for i in await inputs_of(rig.db, t.org.id, run.id) if i.media_asset_id == media[0]
    ]
    await rig.storage.put_bytes(victim.rendition_key, b"not the rendition", "image/jpeg")
    await rig.run_all()
    assert await run_status(rig.db, t.org.id, run.id) == "partially_succeeded"
    failed = [i for i in await inputs_of(rig.db, t.org.id, run.id) if i.status == "failed"]
    assert [i.error_code for i in failed] == ["media_integrity_mismatch"]


async def test_transient_unavailability_retries_the_whole_request(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    rig.client.unavailable = 1
    assert (await rig.run_once()) is Outcome.RESCHEDULED
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    await make_due(rig.db, t.org.id, chunk.job_id)
    assert (await rig.run_once()) is Outcome.SUCCEEDED
    assert await run_status(rig.db, t.org.id, run.id) == "succeeded"


async def test_expired_result_fails_the_chunk(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    now = [1_000.0]
    rig.client.clock = lambda: now[0]
    run = await rig.start(t, insp)

    async def crash(_c: object) -> None:
        raise RuntimeError("boom")

    rig.handler.after_submit = crash
    await rig.run_once()
    rig.handler.after_submit = None
    now[0] += rig.client.retention_s + 1
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    await make_due(rig.db, t.org.id, chunk.job_id)
    assert (await rig.run_once()) is Outcome.FAILED
    (after,) = await chunks_of(rig.db, t.org.id, run.id)
    assert after.error_code == "inference_result_expired"
    assert await run_status(rig.db, t.org.id, run.id) == "failed"


async def test_user_retry_creates_a_new_run_for_failed_inputs(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, media = await _setup(rig, two_orgs, 2)
    rig.client.item_errors[media[0]] = ("unreadable_image", False)
    run = await rig.start(t, insp)
    with pytest.raises(Conflict):  # not finished yet
        await rig.runs.retry(t.ctx, run.id, idempotency_key="r-0", path="/r")
    await rig.run_all()
    rig.client.item_errors.clear()
    retry = await rig.runs.retry(t.ctx, run.id, idempotency_key="r-1", path="/r")
    assert retry.retry_of_model_run_id == run.id
    assert retry.progress.total == 1
    assert [i.media_asset_id for i in await inputs_of(rig.db, t.org.id, retry.id)] == [media[0]]
    again = await rig.runs.retry(t.ctx, run.id, idempotency_key="r-1", path="/r")
    assert again.id == retry.id
    await rig.run_all()
    assert await run_status(rig.db, t.org.id, retry.id) == "succeeded"
    # the original run keeps its partial result
    assert await run_status(rig.db, t.org.id, run.id) == "partially_succeeded"


async def test_exhausted_attempts_fail_the_run(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    rig.client.unavailable = 1000
    outcome = None
    for _ in range(10):
        outcome = await rig.run_once()
        if outcome is Outcome.FAILED:
            break
        await make_due(rig.db, t.org.id, chunk.job_id)
    assert outcome is Outcome.FAILED
    assert await run_status(rig.db, t.org.id, run.id) == "failed"
    (after,) = await chunks_of(rig.db, t.org.id, run.id)
    assert after.status == "failed"
    assert after.error_code == "attempts_exhausted"
    assert all(i.status == "failed" for i in await inputs_of(rig.db, t.org.id, run.id))


async def test_lapsed_lease_on_the_last_attempt_is_repaired_only_by_an_explicit_reconcile(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    from app.modules.jobs import service as jobs

    # Claim and let the lease lapse until the claim function fails the job itself.
    for _ in range(20):
        claim = await jobs.claim(rig.db, "ghost", [JobKind.INFERENCE_CHUNK], 30)
        if claim is None:
            break
        await expire_lease(rig.db, t.org.id, chunk.job_id)
    assert await rig.run_once() is None
    # Reads never write: GET shows the run as it is, and changes nothing.
    before = await rows(
        rig.db,
        t.org.id,
        "SELECT status, finished_at, error_code FROM core.model_run_chunk WHERE id = :c",
        c=chunk.id,
    )
    for _ in range(2):
        out = await rig.runs.get(t.ctx, run.id)
        assert out.status in ("queued", "running")
        await rig.runs.inputs(t.ctx, run.id, cursor=None, limit=10)
    after = await rows(
        rig.db,
        t.org.id,
        "SELECT status, finished_at, error_code FROM core.model_run_chunk WHERE id = :c",
        c=chunk.id,
    )
    assert [tuple(r) for r in before] == [tuple(r) for r in after]
    assert before[0].status == "pending"
    # The explicit operation repairs it (idempotently).
    out = await rig.runs.reconcile(t.ctx, run.id)
    assert out.status == "failed"
    assert out.error is not None
    assert (await rig.runs.reconcile(t.ctx, run.id)).status == "failed"


# ------------------------------------------------------------------- fencing


async def test_stale_execution_cannot_write_results(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    held = {}

    async def stall(c: Claim) -> None:
        # A is "alive but stalled": its lease lapses, B takes over and finishes,
        # then A resumes.
        held["a"] = c
        rig.handler.after_submit = None
        await expire_lease(rig.db, t.org.id, chunk.job_id)
        other = rig.worker("worker-b")
        assert (await other.run_once()) is Outcome.SUCCEEDED

    rig.handler.after_submit = stall
    outcome = await rig.run_once()  # worker A
    assert outcome is Outcome.NOT_CURRENT
    preds = await predictions_of(rig.db, t.org.id, run.id)
    (after,) = await chunks_of(rig.db, t.org.id, run.id)
    assert after.finalized_execution_id != held["a"].execution_id
    assert len(preds) == len({(p.media_asset_id, p.result_index) for p in preds})
    assert all(p.model_run_chunk_id == chunk.id for p in preds)
    assert {p.job_execution_id for p in preds} == {after.finalized_execution_id}


async def test_duplicate_delivery_is_harmless(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    """The same chunk's result delivered twice (a second execution after the
    first finished) writes nothing new and does not reopen anything."""
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    seen = {}

    async def hook(c: Claim) -> None:
        seen["claim"] = c

    rig.handler.after_submit = hook
    assert (await rig.run_once()) is Outcome.SUCCEEDED
    rig.handler.after_submit = None
    before = await predictions_of(rig.db, t.org.id, run.id)
    (chunk,) = await chunks_of(rig.db, t.org.id, run.id)
    # Deliver again as the (finished) execution would be redelivered: the
    # handler sees a final chunk and does nothing.
    result = await rig.handler.run(seen["claim"])
    assert result is None
    after = await predictions_of(rig.db, t.org.id, run.id)
    assert [p.id for p in before] == [p.id for p in after]
    (again,) = await chunks_of(rig.db, t.org.id, run.id)
    assert again.finalized_execution_id == chunk.finalized_execution_id
    assert await run_status(rig.db, t.org.id, run.id) == "succeeded"


# --------------------------------------------------------------- cancellation


async def test_cancel_before_any_work_cancels_everything(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs)
    run = await rig.start(t, insp)
    out = await rig.runs.cancel(t.ctx, run.id, None)
    assert out.status == "cancelled"
    assert out.cancel_requested_at is not None
    assert await rig.run_once() is None  # nothing left to claim
    assert {i.status for i in await inputs_of(rig.db, t.org.id, run.id)} == {"cancelled"}
    assert (await rig.runs.cancel(t.ctx, run.id, None)).status == "cancelled"  # repeat: ok
    assert await predictions_of(rig.db, t.org.id, run.id) == []


async def test_cancel_after_a_chunk_keeps_its_results(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs)
    run = await rig.start(t, insp)
    assert (await rig.run_once()) is Outcome.SUCCEEDED
    kept = await predictions_of(rig.db, t.org.id, run.id)
    assert kept
    out = await rig.runs.cancel(t.ctx, run.id, None)
    assert out.status == "partially_succeeded"
    assert await predictions_of(rig.db, t.org.id, run.id) == kept
    statuses = sorted(i.status for i in await inputs_of(rig.db, t.org.id, run.id))
    assert statuses == ["cancelled", "succeeded", "succeeded"]


async def test_cancel_of_a_finished_run_conflicts(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 2)
    run = await rig.start(t, insp)
    await rig.run_all()
    with pytest.raises(Conflict):
        await rig.runs.cancel(t.ctx, run.id, None)


async def test_cancel_racing_the_worker_never_deadlocks(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, insp, _ = await _setup(rig, two_orgs, 4)
    run = await rig.start(t, insp)
    results = await asyncio.wait_for(
        asyncio.gather(rig.run_all(), rig.runs.cancel(t.ctx, run.id, None), return_exceptions=True),
        timeout=60,
    )
    assert not any(isinstance(r, BaseException) and not isinstance(r, Conflict) for r in results)
    final = await run_status(rig.db, t.org.id, run.id)
    assert final in {"succeeded", "partially_succeeded", "cancelled"}


async def test_tenant_cannot_see_or_cancel_another_orgs_run(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, b = two_orgs
    insp = a.domain.load_inspection
    await rig.images(a, 1, insp)
    run = await rig.start(a, insp)
    from app.core.errors import NotFound

    with pytest.raises(NotFound):
        await rig.runs.get(b.ctx, run.id)
    with pytest.raises(NotFound):
        await rig.runs.cancel(b.ctx, run.id, None)
    with pytest.raises((ValidationFailed, Conflict, NotFound)):
        await rig.runs.create(
            b.ctx,
            ModelRunCreate(inspection_id=insp),
            idempotency_key="x",
            path="/model-runs",
        )


def test_the_mock_is_the_configured_adapter(rig: Rig) -> None:
    assert isinstance(rig.client, MockInferenceClient)
    assert rig.client.source == "mock"
