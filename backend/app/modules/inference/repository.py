"""SQL for model runs, chunks, inputs and predictions (DATABASE.md §4.5).

Every statement runs in a ``tenant_session`` and names the organisation
explicitly as well as through RLS. Values are always bound parameters.
Predictions are only ever inserted (the table refuses UPDATE and DELETE).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, TEXT, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.inference.normalise import PredictionDraft

FINAL_RUN = ("succeeded", "partially_succeeded", "failed", "cancelled")
FINAL_CHUNK = ("completed", "failed", "cancelled")

_RUN = (
    "r.id, r.organization_id, r.inspection_id, r.context, r.tasks, r.options, r.status, "
    "r.cancel_requested_at, r.retry_of_model_run_id, r.adapter, r.source, r.contract_version, "
    "r.model_name, r.model_version, r.taxonomy_id, r.taxonomy_version, r.input_count, "
    "r.error_code, r.requested_by, r.queued_at, r.started_at, r.finished_at"
)

# Media a run may use: uploaded images whose rendition succeeded.
_ELIGIBLE = text(
    "SELECT id, rendition_key, rendition_sha256, rendition_width, rendition_height, "
    "rendition_version FROM core.media_asset "
    "WHERE organization_id = :org AND inspection_id = :inspection AND kind = 'image' "
    "AND status = 'uploaded' AND processing_status = 'succeeded' AND rendition_key IS NOT NULL "
    "AND (CAST(:ids AS uuid[]) IS NULL OR id = ANY (CAST(:ids AS uuid[]))) "
    "ORDER BY id"
).bindparams(bindparam("ids", type_=ARRAY(UUID(as_uuid=True))))


async def eligible_media(
    s: AsyncSession, org: uuid.UUID, inspection_id: uuid.UUID, ids: Sequence[uuid.UUID] | None
) -> list[RowMapping]:
    rows = await s.execute(
        _ELIGIBLE,
        {"org": org, "inspection": inspection_id, "ids": list(ids) if ids is not None else None},
    )
    return list(rows.mappings())


async def insert_run(s: AsyncSession, values: dict[str, Any]) -> None:
    await s.execute(
        text(
            "INSERT INTO core.model_run (id, organization_id, inspection_id, context, tasks, "
            "options, retry_of_model_run_id, adapter, source, contract_version, model_name, "
            "model_version, taxonomy_id, taxonomy_version, input_count, requested_by) VALUES "
            "(:id, :org, :inspection_id, :context, :tasks, CAST(:options AS jsonb), :retry_of, "
            ":adapter, :source, :contract_version, :model_name, :model_version, :taxonomy_id, "
            ":taxonomy_version, :input_count, :requested_by)"
        ).bindparams(bindparam("tasks", type_=ARRAY(TEXT))),
        {**values, "options": json.dumps(values["options"])},
    )


async def insert_chunk(
    s: AsyncSession,
    org: uuid.UUID,
    chunk_id: uuid.UUID,
    run_id: uuid.UUID,
    sequence_no: int,
    fingerprint: str,
) -> None:
    await s.execute(
        text(
            "INSERT INTO core.model_run_chunk (id, organization_id, model_run_id, sequence_no, "
            "request_fingerprint) VALUES (:id, :org, :run, :seq, :fingerprint)"
        ),
        {"id": chunk_id, "org": org, "run": run_id, "seq": sequence_no, "fingerprint": fingerprint},
    )


async def insert_inputs(s: AsyncSession, rows: list[dict[str, Any]]) -> None:
    await s.execute(
        text(
            "INSERT INTO core.model_run_input (id, organization_id, model_run_id, "
            "model_run_chunk_id, inspection_id, media_asset_id, ordinal, rendition_key, "
            "rendition_sha256, rendition_width, rendition_height, preprocessing_version) VALUES "
            "(:id, :org, :run, :chunk, :inspection, :media, :ordinal, :rendition_key, :sha256, "
            ":width, :height, :preprocessing_version)"
        ),
        rows,
    )


async def get_run(
    s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    rows = await s.execute(
        text(
            f"SELECT {_RUN} FROM core.model_run r WHERE r.organization_id = :org AND r.id = :id"
            + (" FOR UPDATE" if lock else "")
        ),
        {"org": org, "id": run_id},
    )
    return rows.mappings().first()


async def list_runs(
    s: AsyncSession,
    org: uuid.UUID,
    *,
    inspection_id: uuid.UUID | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[RowMapping]:
    rows = await s.execute(
        text(
            f"SELECT {_RUN} FROM core.model_run r WHERE r.organization_id = :org "
            "AND (CAST(:inspection AS uuid) IS NULL OR r.inspection_id = :inspection) "
            "AND (CAST(:cursor AS uuid) IS NULL OR r.id < CAST(:cursor AS uuid)) "
            "ORDER BY r.id DESC LIMIT :limit"
        ),
        {"org": org, "inspection": inspection_id, "cursor": cursor, "limit": limit + 1},
    )
    return list(rows.mappings())


async def input_counts(
    s: AsyncSession, org: uuid.UUID, run_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[str, int]]:
    rows = await s.execute(
        text(
            "SELECT model_run_id, status, count(*) AS n FROM core.model_run_input "
            "WHERE organization_id = :org AND model_run_id = ANY (:ids) "
            "GROUP BY model_run_id, status"
        ).bindparams(bindparam("ids", type_=ARRAY(UUID(as_uuid=True)))),
        {"org": org, "ids": list(run_ids)},
    )
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for r in rows.mappings():
        counts.setdefault(r["model_run_id"], {})[r["status"]] = r["n"]
    return counts


async def first_error(s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID) -> str | None:
    """The most frequent input error code of a run (its summary error)."""
    rows = await s.execute(
        text(
            "SELECT error_code FROM core.model_run_input WHERE organization_id = :org "
            "AND model_run_id = :run AND status = 'failed' "
            "GROUP BY error_code ORDER BY count(*) DESC, error_code LIMIT 1"
        ),
        {"org": org, "run": run_id},
    )
    value: str | None = rows.scalar_one_or_none()
    return value


async def any_chunk_started(s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID) -> bool:
    rows = await s.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM core.model_run_chunk WHERE organization_id = :org "
            "AND model_run_id = :run AND status <> 'pending')"
        ),
        {"org": org, "run": run_id},
    )
    return bool(rows.scalar_one())


async def set_run_status(
    s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID, status: str, error_code: str | None
) -> None:
    final = status in FINAL_RUN
    await s.execute(
        text(
            "UPDATE core.model_run SET status = :status, error_code = :code, "
            "started_at = CASE WHEN CAST(:status AS text) <> 'queued' "
            "THEN coalesce(started_at, now()) "
            "ELSE started_at END, "
            "finished_at = CASE WHEN CAST(:final AS boolean) THEN now() ELSE NULL END "
            "WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": run_id, "status": status, "code": error_code, "final": final},
    )


async def request_cancel(s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID) -> bool:
    rows = await s.execute(
        text(
            "UPDATE core.model_run SET cancel_requested_at = now() WHERE organization_id = :org "
            "AND id = :id AND cancel_requested_at IS NULL RETURNING id"
        ),
        {"org": org, "id": run_id},
    )
    return rows.first() is not None


# ------------------------------------------------------------------- chunks


async def get_chunk(
    s: AsyncSession, org: uuid.UUID, chunk_id: uuid.UUID, *, lock: bool = False
) -> RowMapping | None:
    rows = await s.execute(
        text(
            "SELECT id, model_run_id, sequence_no, request_fingerprint, status, submitted_at, "
            "finalized_execution_id, raw_result_key, error_code FROM core.model_run_chunk "
            "WHERE organization_id = :org AND id = :id" + (" FOR UPDATE" if lock else "")
        ),
        {"org": org, "id": chunk_id},
    )
    return rows.mappings().first()


async def chunk_inputs(s: AsyncSession, org: uuid.UUID, chunk_id: uuid.UUID) -> list[RowMapping]:
    rows = await s.execute(
        text(
            "SELECT id, media_asset_id, ordinal, rendition_key, rendition_sha256, "
            "rendition_width, rendition_height, status FROM core.model_run_input "
            "WHERE organization_id = :org AND model_run_chunk_id = :chunk ORDER BY ordinal"
        ),
        {"org": org, "chunk": chunk_id},
    )
    return list(rows.mappings())


async def start_chunk(s: AsyncSession, org: uuid.UUID, chunk_id: uuid.UUID) -> None:
    await s.execute(
        text(
            "UPDATE core.model_run_chunk SET status = 'in_progress', "
            "started_at = coalesce(started_at, now()) "
            "WHERE organization_id = :org AND id = :id AND status = 'pending'"
        ),
        {"org": org, "id": chunk_id},
    )


async def mark_submitted(s: AsyncSession, org: uuid.UUID, chunk_id: uuid.UUID) -> None:
    await s.execute(
        text(
            "UPDATE core.model_run_chunk SET submitted_at = now() WHERE organization_id = :org "
            "AND id = :id AND submitted_at IS NULL AND status = 'in_progress'"
        ),
        {"org": org, "id": chunk_id},
    )


async def complete_chunk(
    s: AsyncSession,
    org: uuid.UUID,
    chunk_id: uuid.UUID,
    execution_id: uuid.UUID,
    raw_result_key: str,
) -> None:
    await s.execute(
        text(
            "UPDATE core.model_run_chunk SET status = 'completed', "
            "finalized_execution_id = :execution, raw_result_key = :key, "
            "submitted_at = coalesce(submitted_at, now()), finished_at = now() "
            "WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": chunk_id, "execution": execution_id, "key": raw_result_key},
    )


async def end_chunk(
    s: AsyncSession, org: uuid.UUID, chunk_id: uuid.UUID, status: str, error_code: str | None
) -> None:
    """``failed`` or ``cancelled``: the chunk and its still-pending inputs."""
    assert status in ("failed", "cancelled")
    await s.execute(
        text(
            "UPDATE core.model_run_chunk SET status = :status, error_code = :code, "
            "finished_at = now() WHERE organization_id = :org AND id = :id"
        ),
        {"org": org, "id": chunk_id, "status": status, "code": error_code},
    )
    await s.execute(
        text(
            "UPDATE core.model_run_input SET status = :status, finished_at = now(), "
            "error_code = :code, error_retryable = CASE WHEN CAST(:status AS text) = 'failed' "
            "THEN CAST(:retryable AS boolean) END "
            "WHERE organization_id = :org AND model_run_chunk_id = :id AND status = 'pending'"
        ),
        {
            "org": org,
            "id": chunk_id,
            "status": status,
            "code": error_code,
            # A chunk fails only for a whole-request reason: the user may retry it.
            "retryable": True,
        },
    )


async def finish_input(
    s: AsyncSession,
    org: uuid.UUID,
    input_id: uuid.UUID,
    status: str,
    error_code: str | None,
    retryable: bool | None,
) -> None:
    await s.execute(
        text(
            "UPDATE core.model_run_input SET status = :status, error_code = :code, "
            "error_retryable = :retryable, finished_at = now() "
            "WHERE organization_id = :org AND id = :id AND status = 'pending'"
        ),
        {"org": org, "id": input_id, "status": status, "code": error_code, "retryable": retryable},
    )


async def chunk_jobs(s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID) -> list[RowMapping]:
    """Each chunk with its job, ordered by job id (the lock order for cancel)."""
    rows = await s.execute(
        text(
            "SELECT c.id AS chunk_id, c.status AS chunk_status, j.id AS job_id, "
            "j.status AS job_status, j.last_error_code FROM core.model_run_chunk c "
            "JOIN core.job j ON j.organization_id = c.organization_id "
            "AND j.model_run_chunk_id = c.id "
            "WHERE c.organization_id = :org AND c.model_run_id = :run ORDER BY j.id"
        ),
        {"org": org, "run": run_id},
    )
    return list(rows.mappings())


# -------------------------------------------------------------- predictions


async def insert_predictions(
    s: AsyncSession,
    org: uuid.UUID,
    run: RowMapping,
    chunk_id: uuid.UUID,
    execution_id: uuid.UUID,
    provenance: dict[str, str],
    drafts: Sequence[PredictionDraft],
) -> int:
    """Insert once: a repeated delivery conflicts on (chunk, media, index) and
    is ignored. Returns the number of rows actually inserted."""
    inserted = 0
    for d in drafts:
        rows = await s.execute(
            text(
                "INSERT INTO core.prediction (id, organization_id, model_run_id, "
                "model_run_chunk_id, model_run_input_id, media_asset_id, job_execution_id, "
                "result_index, type, taxonomy_id, taxonomy_version, label_code, confidence, "
                "payload, contract_version, model_name, model_version, source) VALUES "
                "(:id, :org, :run, :chunk, :input, :media, :execution, :index, :type, "
                ":taxonomy_id, :taxonomy_version, :label, :confidence, CAST(:payload AS jsonb), "
                ":contract_version, :model_name, :model_version, :source) "
                "ON CONFLICT (model_run_chunk_id, media_asset_id, result_index) DO NOTHING "
                "RETURNING id"
            ),
            {
                "id": uuid.uuid7(),
                "org": org,
                "run": run["id"],
                "chunk": chunk_id,
                "input": d.input_id,
                "media": d.media_id,
                "execution": execution_id,
                "index": d.result_index,
                "type": d.type,
                "label": d.label_code,
                "confidence": d.confidence,
                "payload": json.dumps(d.payload),
                "source": run["source"],
                **provenance,
            },
        )
        inserted += rows.first() is not None
    return inserted


_PREDICTION = (
    "p.id, p.model_run_id, p.media_asset_id, p.type, p.taxonomy_id, p.taxonomy_version, "
    "p.label_code, p.confidence, p.payload, p.contract_version, p.model_name, p.model_version, "
    "p.source, p.created_at, "
    "rv.id AS review_id, rv.decision AS review_decision, "
    "rv.corrected_label_code AS review_label, rv.corrected_payload AS review_payload, "
    "rv.reviewer_id AS review_reviewer_id, rv.created_at AS review_created_at"
)
# The current review is the latest one (reviews are append-only).
_LATEST_REVIEW = (
    "LEFT JOIN LATERAL (SELECT h.id, h.decision, h.corrected_label_code, h.corrected_payload, "
    "h.reviewer_id, h.created_at FROM core.human_review h "
    "WHERE h.organization_id = p.organization_id AND h.prediction_id = p.id "
    "ORDER BY h.created_at DESC, h.id DESC LIMIT 1) rv ON true"
)


async def list_predictions(
    s: AsyncSession,
    org: uuid.UUID,
    run_id: uuid.UUID,
    *,
    media_id: uuid.UUID | None,
    type_: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[RowMapping]:
    rows = await s.execute(
        text(
            f"SELECT {_PREDICTION} FROM core.prediction p {_LATEST_REVIEW} "
            "WHERE p.organization_id = :org AND p.model_run_id = :run "
            "AND (CAST(:media AS uuid) IS NULL OR p.media_asset_id = :media) "
            "AND (CAST(:type AS text) IS NULL OR p.type = :type) "
            "AND (CAST(:cursor AS uuid) IS NULL OR p.id > CAST(:cursor AS uuid)) "
            "ORDER BY p.id LIMIT :limit"
        ),
        {
            "org": org,
            "run": run_id,
            "media": media_id,
            "type": type_,
            "cursor": cursor,
            "limit": limit + 1,
        },
    )
    return list(rows.mappings())


async def get_prediction(
    s: AsyncSession, org: uuid.UUID, prediction_id: uuid.UUID
) -> RowMapping | None:
    rows = await s.execute(
        text(
            f"SELECT {_PREDICTION} FROM core.prediction p {_LATEST_REVIEW} "
            "WHERE p.organization_id = :org AND p.id = :id"
        ),
        {"org": org, "id": prediction_id},
    )
    return rows.mappings().first()


async def list_inputs(
    s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
) -> list[RowMapping]:
    rows = await s.execute(
        text(
            "SELECT i.id, i.media_asset_id, i.model_run_chunk_id, i.status, i.error_code, "
            "i.error_retryable, i.rendition_sha256, i.rendition_width, i.rendition_height, "
            "i.preprocessing_version, i.finished_at, "
            "(SELECT count(*) FROM core.prediction p WHERE p.organization_id = i.organization_id "
            " AND p.model_run_input_id = i.id) AS prediction_count "
            "FROM core.model_run_input i WHERE i.organization_id = :org AND i.model_run_id = :run "
            "AND (CAST(:cursor AS uuid) IS NULL OR i.id > CAST(:cursor AS uuid)) "
            "ORDER BY i.id LIMIT :limit"
        ),
        {"org": org, "run": run_id, "cursor": cursor, "limit": limit + 1},
    )
    return list(rows.mappings())


async def retryable_media(s: AsyncSession, org: uuid.UUID, run_id: uuid.UUID) -> list[uuid.UUID]:
    """Media whose input failed or was cancelled (candidates for a user retry)."""
    rows = await s.execute(
        text(
            "SELECT media_asset_id FROM core.model_run_input WHERE organization_id = :org "
            "AND model_run_id = :run AND status IN ('failed', 'cancelled') ORDER BY media_asset_id"
        ),
        {"org": org, "run": run_id},
    )
    return list(rows.scalars())
