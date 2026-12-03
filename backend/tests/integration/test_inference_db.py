"""Database-level guarantees of the model-run tables, as ``core_app`` (Task 08)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.tenancy import tenant_session
from app.modules.reviews.schemas import PredictionReviewCreate
from app.modules.reviews.service import ReviewService
from tests.integration.inferencekit import (
    Rig,
    chunks_of,
    inputs_of,
    predictions_of,
    rows,
)
from tests.integration.mediakit import Tenant

pytestmark = pytest.mark.integration


async def _done(rig: Rig, two_orgs: tuple[Tenant, Tenant]):  # type: ignore[no-untyped-def]
    a, b = two_orgs
    insp = a.domain.load_inspection
    await rig.images(a, 2, insp)
    run = await rig.start(a, insp)
    await rig.run_all()
    return a, b, run


async def _refused(rig: Rig, t: Tenant, sql: str, **params: object) -> None:
    with pytest.raises(DBAPIError):
        async with tenant_session(rig.db, t.ctx) as s:
            await s.execute(text(sql), params)


async def test_predictions_and_reviews_are_append_only(rig: Rig, two_orgs) -> None:  # type: ignore[no-untyped-def]
    a, _, run = await _done(rig, two_orgs)
    (pred, *_) = await predictions_of(rig.db, a.org.id, run.id)
    review = await ReviewService(rig.db).review_prediction(
        a.ctx, pred.id, PredictionReviewCreate(decision="accepted"), None
    )
    await _refused(rig, a, "UPDATE core.prediction SET label_code = 'x' WHERE id = :i", i=pred.id)
    await _refused(rig, a, "UPDATE core.prediction SET confidence = 0.5 WHERE id = :i", i=pred.id)
    await _refused(rig, a, "DELETE FROM core.prediction WHERE id = :i", i=pred.id)
    await _refused(rig, a, "TRUNCATE core.prediction")
    await _refused(
        rig, a, "UPDATE core.human_review SET decision = 'rejected' WHERE id = :i", i=review.id
    )
    await _refused(rig, a, "DELETE FROM core.human_review WHERE id = :i", i=review.id)
    for table in ("model_run", "model_run_chunk", "model_run_input"):
        await _refused(rig, a, f"DELETE FROM core.{table}")


async def test_identity_and_terminal_states_are_immutable(rig: Rig, two_orgs) -> None:  # type: ignore[no-untyped-def]
    a, _, run = await _done(rig, two_orgs)
    (chunk, *_) = await chunks_of(rig.db, a.org.id, run.id)
    (inp, *_) = await inputs_of(rig.db, a.org.id, run.id)
    await _refused(rig, a, "UPDATE core.model_run SET status = 'queued' WHERE id = :i", i=run.id)
    await _refused(rig, a, "UPDATE core.model_run SET status = 'failed' WHERE id = :i", i=run.id)
    await _refused(
        rig, a, "UPDATE core.model_run_chunk SET status = 'pending' WHERE id = :i", i=chunk.id
    )
    await _refused(
        rig,
        a,
        "UPDATE core.model_run_input SET status = 'pending' WHERE id = :i",
        i=inp.id,
    )
    # the frozen request cannot be edited (no column grant, and a guard)
    await _refused(
        rig,
        a,
        "UPDATE core.model_run_chunk SET request_fingerprint = repeat('0', 64) WHERE id = :i",
        i=chunk.id,
    )
    await _refused(
        rig, a, "UPDATE core.model_run_input SET rendition_width = 1 WHERE id = :i", i=inp.id
    )


async def test_an_input_must_belong_to_the_runs_inspection(rig: Rig, two_orgs) -> None:  # type: ignore[no-untyped-def]
    a, _, run = await _done(rig, two_orgs)
    # media on the other (survey) inspection of the same organisation
    (other,) = await rig.images(a, 1, a.domain.survey_inspection)
    (chunk, *_) = await chunks_of(rig.db, a.org.id, run.id)
    (inp, *_) = await inputs_of(rig.db, a.org.id, run.id)
    await _refused(
        rig,
        a,
        "INSERT INTO core.model_run_input (organization_id, model_run_id, inspection_id, "
        "model_run_chunk_id, media_asset_id, ordinal, rendition_key, rendition_sha256, "
        "rendition_width, rendition_height, preprocessing_version) "
        "VALUES (:org, :run, :insp, :chunk, :media, 99, :key, :sha, 10, 10, 'core-preview-1')",
        org=a.org.id,
        run=run.id,
        insp=a.domain.load_inspection,
        chunk=chunk.id,
        media=other,
        key=inp.rendition_key,
        sha=bytes(inp.rendition_sha256),
    )


async def test_prediction_uniqueness_per_chunk_media_and_index(rig: Rig, two_orgs) -> None:  # type: ignore[no-untyped-def]
    a, _, run = await _done(rig, two_orgs)
    (pred, *_) = await predictions_of(rig.db, a.org.id, run.id)
    with pytest.raises(DBAPIError):
        async with tenant_session(rig.db, a.ctx) as s:
            await s.execute(
                text(
                    "INSERT INTO core.prediction (organization_id, model_run_id, "
                    "model_run_chunk_id, "
                    "model_run_input_id, media_asset_id, job_execution_id, result_index, type, "
                    "label_code, confidence, payload, contract_version, model_name, model_version, "
                    "taxonomy_id, taxonomy_version, source) "
                    "SELECT organization_id, model_run_id, model_run_chunk_id, model_run_input_id, "
                    "media_asset_id, job_execution_id, result_index, type, label_code, confidence, "
                    "payload, contract_version, model_name, model_version, taxonomy_id, "
                    "taxonomy_version, source FROM core.prediction WHERE id = :i"
                ),
                {"i": pred.id},
            )


async def test_tables_are_isolated_between_organisations(rig: Rig, two_orgs) -> None:  # type: ignore[no-untyped-def]
    a, b, run = await _done(rig, two_orgs)
    (pred, *_) = await predictions_of(rig.db, a.org.id, run.id)
    await ReviewService(rig.db).review_prediction(
        a.ctx, pred.id, PredictionReviewCreate(decision="rejected"), None
    )
    for table in (
        "model_run",
        "model_run_chunk",
        "model_run_input",
        "prediction",
        "human_review",
    ):
        mine = await rows(rig.db, a.org.id, f"SELECT count(*) AS n FROM core.{table}")
        theirs = await rows(rig.db, b.org.id, f"SELECT count(*) AS n FROM core.{table}")
        assert mine[0].n > 0, table
        assert theirs[0].n == 0, table
    # b cannot write rows that name a's organisation or a's run
    await _refused(
        rig,
        b,
        "INSERT INTO core.human_review (organization_id, prediction_id, media_asset_id, "
        "reviewer_id, decision) VALUES (:org, :p, :m, :u, 'accepted')",
        org=a.org.id,
        u=b.admin.user_id,
        p=pred.id,
        m=pred.media_asset_id,
    )


async def test_job_targets_are_typed(rig: Rig, two_orgs) -> None:  # type: ignore[no-untyped-def]
    a, _, run = await _done(rig, two_orgs)
    (chunk, *_) = await chunks_of(rig.db, a.org.id, run.id)
    # an inference job needs a chunk target and nothing else
    await _refused(
        rig,
        a,
        "INSERT INTO core.job (organization_id, kind, status, available_at, max_attempts) "
        "VALUES (:org, 'inference_chunk', 'queued', now(), 3)",
        org=a.org.id,
    )
    await _refused(
        rig,
        a,
        "INSERT INTO core.job (organization_id, kind, status, available_at, max_attempts, "
        "model_run_chunk_id, media_asset_id) VALUES (:org, 'inference_chunk', 'queued', now(), 3, "
        ":c, :m)",
        org=a.org.id,
        c=chunk.id,
        m=uuid.uuid4(),
    )
    # and one job per chunk
    await _refused(
        rig,
        a,
        "INSERT INTO core.job (organization_id, kind, status, available_at, max_attempts, "
        "model_run_chunk_id) VALUES (:org, 'inference_chunk', 'queued', now(), 3, :c)",
        org=a.org.id,
        c=chunk.id,
    )
