"""Model runs, chunks, inputs, predictions and human reviews; inference_chunk jobs.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03

Phase 1.1 Task 08 (DATABASE.md §4.5, DATA_FLOW.md §3-6, D-020, D-024, D-025,
D-027).

* ``model_run``: one inference request over media of one **open** inspection
  (a trigger takes ``FOR SHARE`` on the inspection, like media). Its rollup
  status follows DATA_FLOW §4.4; terminal states never change.
* ``model_run_chunk``: one frozen batch. Its ``id`` is the inference
  ``request_id`` and its ``request_fingerprint`` never changes. The
  authoritative raw result must lie under the finalising execution's prefix.
* ``model_run_input``: one media item, with the exact rendition snapshot
  (key, SHA-256, size, preprocessing version) frozen at creation. A composite
  foreign key makes the media belong to the run's inspection.
* ``prediction`` and ``human_review``: append-only (no UPDATE, DELETE or
  TRUNCATE; ``core_app`` has SELECT and INSERT only).
* ``job`` gains the typed target ``model_run_chunk_id`` and the kind
  ``inference_chunk``; ``core.claim_next_job`` is recreated to return it
  (dropped as ``core_job_claimer`` via SET ROLE, then created, granted and
  handed over exactly as in 0004).
* ``media_asset.rendition_version`` records which rendition code made the
  preview (existing previews were all made by ``core-preview-1``).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = ("media_pending_expiry", "media_rendition")
KINDS = (*OLD_KINDS, "inference_chunk")
_OLD_KINDS_SQL = ", ".join(f"'{k}'" for k in OLD_KINDS)
_KINDS_SQL = ", ".join(f"'{k}'" for k in KINDS)
_CLAIM_SIGNATURE = "core.claim_next_job(text, text[], integer)"
_ERROR_CODE = "'^[a-z][a-z0-9_]{0,63}$'"
_TASKS = "ARRAY['instance', 'region', 'composition']::text[]"


def _replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise RuntimeError(f"migration template drifted: {old[:40]!r}")
    return text.replace(old, new)


# --- 0004's job guard and claim function, verbatim (the downgrade restores them).
_JOB_GUARD_0004 = """CREATE FUNCTION core.job_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.kind IS DISTINCT FROM OLD.kind
     OR NEW.media_asset_id IS DISTINCT FROM OLD.media_asset_id THEN
    RAISE EXCEPTION 'a job''s organisation, kind and target are fixed'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF OLD.status IN ('succeeded', 'failed', 'cancelled') THEN
    RAISE EXCEPTION 'job % is % and cannot change', OLD.id, OLD.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF NOT (
    (OLD.status = 'queued' AND NEW.status IN ('queued', 'running', 'failed', 'cancelled'))
    OR (OLD.status = 'running'
        AND NEW.status IN ('running', 'queued', 'succeeded', 'failed', 'cancelled'))
  ) THEN
    RAISE EXCEPTION 'job % cannot move from % to %', OLD.id, OLD.status, NEW.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF NEW.current_execution_id IS NOT NULL
     AND NEW.current_execution_id IS DISTINCT FROM OLD.current_execution_id
     AND current_user <> 'core_job_claimer' THEN
    RAISE EXCEPTION 'only core.claim_next_job starts an execution'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END
$fn$;
"""

_CLAIM_FUNCTION_0004_TEMPLATE = """CREATE FUNCTION core.claim_next_job(
  p_worker_id text, p_kinds text[], p_lease_seconds integer
)
RETURNS TABLE (
  job_id uuid, organization_id uuid, kind text, media_asset_id uuid,
  execution_id uuid, attempt_no integer, lease_expires_at timestamptz
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn$
#variable_conflict use_column
DECLARE
  v_job record;
  v_execution uuid;
  v_expires timestamptz;
BEGIN
  IF p_worker_id IS NULL OR pg_catalog.length(p_worker_id) NOT BETWEEN 1 AND 200 THEN
    RAISE EXCEPTION 'invalid worker id' USING ERRCODE = 'invalid_parameter_value';
  END IF;
  IF p_kinds IS NULL OR pg_catalog.cardinality(p_kinds) = 0
     OR NOT (p_kinds OPERATOR(pg_catalog.<@) ARRAY[@@KINDS@@]::text[]) THEN
    RAISE EXCEPTION 'invalid job kinds' USING ERRCODE = 'invalid_parameter_value';
  END IF;
  IF p_lease_seconds IS NULL OR p_lease_seconds NOT BETWEEN 30 AND 3600 THEN
    RAISE EXCEPTION 'lease must be 30 to 3600 seconds' USING ERRCODE = 'invalid_parameter_value';
  END IF;

  LOOP
    SELECT j.id, j.organization_id, j.kind, j.status, j.attempts, j.max_attempts,
           j.current_execution_id, j.media_asset_id
      INTO v_job
      FROM core.job AS j
     WHERE j.kind = ANY (p_kinds)
       AND ((j.status = 'queued' AND j.available_at <= pg_catalog.now())
            OR (j.status = 'running' AND j.lease_expires_at < pg_catalog.now()))
     ORDER BY j.available_at, j.id
     LIMIT 1
       FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN
      RETURN;
    END IF;

    -- Reclaiming an expired lease: the previous execution is lost.
    IF v_job.status = 'running' THEN
      UPDATE core.job_execution AS e
         SET status = 'lost', finished_at = pg_catalog.now(), error_code = 'lease_expired'
       WHERE e.organization_id = v_job.organization_id
         AND e.id = v_job.current_execution_id
         AND e.status = 'running';
    END IF;

    IF v_job.attempts >= v_job.max_attempts THEN
      UPDATE core.job AS j
         SET status = 'failed', current_execution_id = NULL, lease_expires_at = NULL,
             last_error_code = 'attempts_exhausted', finished_at = pg_catalog.now(),
             updated_at = pg_catalog.now()
       WHERE j.id = v_job.id;
      CONTINUE;
    END IF;

    v_execution := pg_catalog.uuidv7();
    v_expires := pg_catalog.now() + pg_catalog.make_interval(secs => p_lease_seconds);
    INSERT INTO core.job_execution
      (id, organization_id, job_id, attempt_no, worker_id, status, lease_seconds)
    VALUES
      (v_execution, v_job.organization_id, v_job.id, v_job.attempts + 1, p_worker_id,
       'running', p_lease_seconds);
    UPDATE core.job AS j
       SET status = 'running', attempts = v_job.attempts + 1,
           current_execution_id = v_execution, lease_expires_at = v_expires,
           updated_at = pg_catalog.now()
     WHERE j.id = v_job.id;

    job_id := v_job.id;
    organization_id := v_job.organization_id;
    kind := v_job.kind;
    media_asset_id := v_job.media_asset_id;
    execution_id := v_execution;
    attempt_no := v_job.attempts + 1;
    lease_expires_at := v_expires;
    RETURN NEXT;
    RETURN;
  END LOOP;
END
$fn$;
"""

_CLAIM_FUNCTION_0004 = _CLAIM_FUNCTION_0004_TEMPLATE.replace("@@KINDS@@", _OLD_KINDS_SQL)

# --- The Task 08 versions, derived from 0004's text so nothing else changes.
_JOB_GUARD = _replace_once(
    _JOB_GUARD_0004,
    "     OR NEW.media_asset_id IS DISTINCT FROM OLD.media_asset_id THEN",
    "     OR NEW.media_asset_id IS DISTINCT FROM OLD.media_asset_id\n"
    "     OR NEW.model_run_chunk_id IS DISTINCT FROM OLD.model_run_chunk_id THEN",
).replace("CREATE FUNCTION core.job_guard()", "CREATE OR REPLACE FUNCTION core.job_guard()")
_JOB_GUARD_RESTORE = _JOB_GUARD_0004.replace(
    "CREATE FUNCTION core.job_guard()", "CREATE OR REPLACE FUNCTION core.job_guard()"
)

_CLAIM_FUNCTION = _CLAIM_FUNCTION_0004_TEMPLATE.replace("@@KINDS@@", _KINDS_SQL)
for _old, _new in (
    (
        "  job_id uuid, organization_id uuid, kind text, media_asset_id uuid,\n",
        "  job_id uuid, organization_id uuid, kind text, media_asset_id uuid,\n"
        "  model_run_chunk_id uuid,\n",
    ),
    (
        "           j.current_execution_id, j.media_asset_id\n",
        "           j.current_execution_id, j.media_asset_id, j.model_run_chunk_id\n",
    ),
    (
        "    media_asset_id := v_job.media_asset_id;\n",
        "    media_asset_id := v_job.media_asset_id;\n"
        "    model_run_chunk_id := v_job.model_run_chunk_id;\n",
    ),
):
    _CLAIM_FUNCTION = _replace_once(_CLAIM_FUNCTION, _old, _new)


def _hand_over_claim_function() -> str:
    """Grants while core_migrator owns it, then ownership to the claimer (0004)."""
    return f"""
REVOKE ALL ON FUNCTION {_CLAIM_SIGNATURE} FROM PUBLIC;
GRANT EXECUTE ON FUNCTION {_CLAIM_SIGNATURE} TO core_app;
GRANT CREATE ON SCHEMA core TO core_job_claimer;
ALTER FUNCTION {_CLAIM_SIGNATURE} OWNER TO core_job_claimer;
REVOKE CREATE ON SCHEMA core FROM core_job_claimer;
"""


_PREREQUISITE = """
DO $check$
BEGIN
  IF NOT pg_catalog.pg_has_role(current_user, 'core_job_claimer', 'SET') THEN
    RAISE EXCEPTION 'core_migrator cannot SET ROLE core_job_claimer'
      USING HINT = 'Run the bootstrap first: uv run python -m app.admin.bootstrap';
  END IF;
END
$check$;
"""

_MEDIA = """
ALTER TABLE core.media_asset ADD COLUMN rendition_version text
  CHECK (rendition_version ~ '^[a-z0-9][a-z0-9.-]{0,49}$');
UPDATE core.media_asset SET rendition_version = 'core-preview-1' WHERE rendition_key IS NOT NULL;
ALTER TABLE core.media_asset ADD CONSTRAINT media_asset_rendition_versioned
  CHECK ((rendition_key IS NULL) = (rendition_version IS NULL));
-- Lets a model-run input prove its media belongs to the run's inspection.
ALTER TABLE core.media_asset ADD CONSTRAINT media_asset_inspection_id_key
  UNIQUE (organization_id, inspection_id, id);
GRANT UPDATE (rendition_version) ON core.media_asset TO core_app;
"""

_TABLES = f"""
CREATE TABLE core.model_run (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  inspection_id   uuid NOT NULL,
  -- Inference context and tasks (mock defaults pending Anika; D-027).
  context         text NOT NULL CHECK (context ~ {_ERROR_CODE}),
  tasks           text[] NOT NULL CHECK (
                    pg_catalog.cardinality(tasks) BETWEEN 1 AND 3
                    AND tasks OPERATOR(pg_catalog.<@) {_TASKS}),
  options         jsonb NOT NULL DEFAULT '{{}}'
                  CHECK (pg_catalog.jsonb_typeof(options) = 'object'),
  status          text NOT NULL DEFAULT 'queued' CHECK (status IN
                    ('queued', 'running', 'succeeded', 'partially_succeeded', 'failed',
                     'cancelled')),
  cancel_requested_at timestamptz,
  retry_of_model_run_id uuid,
  adapter         text NOT NULL CHECK (adapter IN ('mock', 'http')),
  source          text NOT NULL CHECK (source IN ('mock', 'live')),
  contract_version text NOT NULL CHECK (pg_catalog.length(contract_version) BETWEEN 1 AND 50),
  model_name      text NOT NULL CHECK (pg_catalog.length(model_name) BETWEEN 1 AND 100),
  model_version   text NOT NULL CHECK (pg_catalog.length(model_version) BETWEEN 1 AND 100),
  taxonomy_id     text NOT NULL CHECK (pg_catalog.length(taxonomy_id) BETWEEN 1 AND 100),
  taxonomy_version text NOT NULL CHECK (pg_catalog.length(taxonomy_version) BETWEEN 1 AND 50),
  input_count     integer NOT NULL CHECK (input_count >= 1),
  error_code      text CHECK (error_code ~ {_ERROR_CODE}),
  requested_by    uuid REFERENCES core."user" (id) ON DELETE RESTRICT,
  queued_at       timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz,
  finished_at     timestamptz,
  CONSTRAINT model_run_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT model_run_inspection_key UNIQUE (organization_id, id, inspection_id),
  CONSTRAINT model_run_inspection_fkey FOREIGN KEY (organization_id, inspection_id)
    REFERENCES core.inspection (organization_id, id) ON DELETE RESTRICT,
  -- A user retry belongs to the same inspection as the run it retries.
  CONSTRAINT model_run_retry_fkey FOREIGN KEY (organization_id, retry_of_model_run_id, inspection_id)
    REFERENCES core.model_run (organization_id, id, inspection_id) ON DELETE RESTRICT,
  CONSTRAINT model_run_mock_source CHECK ((adapter = 'mock') = (source = 'mock')),
  CONSTRAINT model_run_finished_iff_final CHECK (
    (status IN ('succeeded', 'partially_succeeded', 'failed', 'cancelled'))
    = (finished_at IS NOT NULL)
  ),
  CONSTRAINT model_run_cancelled_was_requested CHECK (
    status <> 'cancelled' OR cancel_requested_at IS NOT NULL
  )
);
CREATE INDEX model_run_inspection_idx ON core.model_run (organization_id, inspection_id, id);

CREATE TABLE core.model_run_chunk (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),  -- the inference request_id
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  model_run_id    uuid NOT NULL,
  sequence_no     integer NOT NULL CHECK (sequence_no >= 1),
  request_fingerprint text NOT NULL CHECK (request_fingerprint ~ '^[0-9a-f]{{64}}$'),
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN
                    ('pending', 'in_progress', 'completed', 'failed', 'cancelled')),
  submitted_at    timestamptz,  -- first time a worker recorded the request as accepted
  finalized_execution_id uuid,
  raw_result_key  text CHECK (pg_catalog.length(raw_result_key) <= 500),
  error_code      text CHECK (error_code ~ {_ERROR_CODE}),
  created_at      timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz,
  finished_at     timestamptz,
  CONSTRAINT model_run_chunk_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT model_run_chunk_run_key UNIQUE (organization_id, id, model_run_id),
  CONSTRAINT model_run_chunk_sequence_key UNIQUE (model_run_id, sequence_no),
  CONSTRAINT model_run_chunk_run_fkey FOREIGN KEY (organization_id, model_run_id)
    REFERENCES core.model_run (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT model_run_chunk_execution_fkey FOREIGN KEY (organization_id, finalized_execution_id)
    REFERENCES core.job_execution (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT model_run_chunk_finished_iff_final CHECK (
    (status IN ('completed', 'failed', 'cancelled')) = (finished_at IS NOT NULL)
  ),
  CONSTRAINT model_run_chunk_completed_has_result CHECK (
    (status = 'completed') = (finalized_execution_id IS NOT NULL AND raw_result_key IS NOT NULL)
  ),
  CONSTRAINT model_run_chunk_failed_has_code CHECK (status <> 'failed' OR error_code IS NOT NULL),
  -- The authoritative raw result lies under the finalising execution's prefix.
  CONSTRAINT model_run_chunk_result_key_scoped CHECK (
    raw_result_key IS NULL OR pg_catalog.starts_with(raw_result_key,
      'orgs/' || organization_id::text || '/model-runs/' || model_run_id::text || '/chunks/'
      || id::text || '/executions/' || finalized_execution_id::text || '/')
  )
);

CREATE TABLE core.model_run_input (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  model_run_id    uuid NOT NULL,
  model_run_chunk_id uuid NOT NULL,
  inspection_id   uuid NOT NULL,
  media_asset_id  uuid NOT NULL,
  ordinal         integer NOT NULL CHECK (ordinal >= 0),  -- position in the chunk's request
  -- The rendition sent, frozen at creation (the request's identity depends on it).
  rendition_key   text NOT NULL CHECK (pg_catalog.length(rendition_key) <= 300),
  rendition_sha256 bytea NOT NULL CHECK (pg_catalog.length(rendition_sha256) = 32),
  rendition_width integer NOT NULL CHECK (rendition_width > 0),
  rendition_height integer NOT NULL CHECK (rendition_height > 0),
  preprocessing_version text NOT NULL
                  CHECK (preprocessing_version ~ '^[a-z0-9][a-z0-9.-]{{0,49}}$'),
  status          text NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'succeeded', 'failed', 'cancelled')),
  error_code      text CHECK (error_code ~ {_ERROR_CODE}),
  error_retryable boolean,
  finished_at     timestamptz,
  CONSTRAINT model_run_input_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT model_run_input_prediction_key
    UNIQUE (organization_id, id, model_run_chunk_id, media_asset_id),
  CONSTRAINT model_run_input_media_key UNIQUE (model_run_id, media_asset_id),
  CONSTRAINT model_run_input_ordinal_key UNIQUE (model_run_chunk_id, ordinal),
  CONSTRAINT model_run_input_chunk_fkey FOREIGN KEY (organization_id, model_run_chunk_id, model_run_id)
    REFERENCES core.model_run_chunk (organization_id, id, model_run_id) ON DELETE RESTRICT,
  CONSTRAINT model_run_input_run_fkey FOREIGN KEY (organization_id, model_run_id, inspection_id)
    REFERENCES core.model_run (organization_id, id, inspection_id) ON DELETE RESTRICT,
  -- The media belongs to the run's inspection.
  CONSTRAINT model_run_input_media_fkey FOREIGN KEY (organization_id, inspection_id, media_asset_id)
    REFERENCES core.media_asset (organization_id, inspection_id, id) ON DELETE RESTRICT,
  CONSTRAINT model_run_input_rendition_scoped CHECK (pg_catalog.starts_with(rendition_key,
    'orgs/' || organization_id::text || '/media/' || media_asset_id::text || '/renditions/')),
  CONSTRAINT model_run_input_finished_iff_final CHECK ((status = 'pending') = (finished_at IS NULL)),
  CONSTRAINT model_run_input_failed_has_code CHECK (
    status <> 'failed' OR (error_code IS NOT NULL AND error_retryable IS NOT NULL)
  )
);
CREATE INDEX model_run_input_media_idx ON core.model_run_input (organization_id, media_asset_id);

CREATE TABLE core.prediction (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  model_run_id    uuid NOT NULL,
  model_run_chunk_id uuid NOT NULL,
  model_run_input_id uuid NOT NULL,
  media_asset_id  uuid NOT NULL,
  job_execution_id uuid NOT NULL,  -- the execution that finalised it
  result_index    integer NOT NULL CHECK (result_index >= 0),
  type            text NOT NULL CHECK (type IN ('instance', 'region', 'composition')),
  taxonomy_id     text NOT NULL CHECK (pg_catalog.length(taxonomy_id) BETWEEN 1 AND 100),
  taxonomy_version text NOT NULL CHECK (pg_catalog.length(taxonomy_version) BETWEEN 1 AND 50),
  label_code      text CHECK (label_code ~ '^[a-z][a-z0-9_.-]{{0,99}}$'),
  confidence      numeric(5,4) CHECK (confidence BETWEEN 0 AND 1),
  payload         jsonb NOT NULL CHECK (pg_catalog.jsonb_typeof(payload) = 'object'),
  contract_version text NOT NULL CHECK (pg_catalog.length(contract_version) BETWEEN 1 AND 50),
  model_name      text NOT NULL CHECK (pg_catalog.length(model_name) BETWEEN 1 AND 100),
  model_version   text NOT NULL CHECK (pg_catalog.length(model_version) BETWEEN 1 AND 100),
  source          text NOT NULL CHECK (source IN ('mock', 'live')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT prediction_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT prediction_media_key UNIQUE (organization_id, id, media_asset_id),
  -- Insert-once finalisation: a repeated delivery conflicts and is ignored.
  CONSTRAINT prediction_result_key UNIQUE (model_run_chunk_id, media_asset_id, result_index),
  CONSTRAINT prediction_input_fkey
    FOREIGN KEY (organization_id, model_run_input_id, model_run_chunk_id, media_asset_id)
    REFERENCES core.model_run_input (organization_id, id, model_run_chunk_id, media_asset_id)
    ON DELETE RESTRICT,
  CONSTRAINT prediction_chunk_fkey FOREIGN KEY (organization_id, model_run_chunk_id, model_run_id)
    REFERENCES core.model_run_chunk (organization_id, id, model_run_id) ON DELETE RESTRICT,
  CONSTRAINT prediction_execution_fkey FOREIGN KEY (organization_id, job_execution_id)
    REFERENCES core.job_execution (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT prediction_label_unless_composition CHECK ((type = 'composition') = (label_code IS NULL)),
  CONSTRAINT prediction_confidence_unless_composition CHECK (
    type = 'composition' OR confidence IS NOT NULL
  )
);
CREATE INDEX prediction_run_media_idx ON core.prediction (organization_id, model_run_id, media_asset_id);
CREATE INDEX prediction_media_idx ON core.prediction (organization_id, media_asset_id);

CREATE TABLE core.human_review (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  prediction_id   uuid,               -- null only for an added (missed) detection
  media_asset_id  uuid NOT NULL,
  reviewer_id     uuid NOT NULL REFERENCES core."user" (id) ON DELETE RESTRICT,
  decision        text NOT NULL CHECK (decision IN ('accepted', 'corrected', 'rejected', 'added')),
  prediction_type text CHECK (prediction_type IN ('instance', 'region')),  -- added only
  taxonomy_id     text CHECK (pg_catalog.length(taxonomy_id) BETWEEN 1 AND 100),
  taxonomy_version text CHECK (pg_catalog.length(taxonomy_version) BETWEEN 1 AND 50),
  corrected_label_code text CHECK (corrected_label_code ~ '^[a-z][a-z0-9_.-]{{0,99}}$'),
  corrected_payload jsonb CHECK (pg_catalog.jsonb_typeof(corrected_payload) = 'object'),
  comment         text CHECK (pg_catalog.length(comment) <= 2000),
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT human_review_org_id_key UNIQUE (organization_id, id),
  -- A review of a prediction is about that prediction's media.
  CONSTRAINT human_review_prediction_fkey FOREIGN KEY (organization_id, prediction_id, media_asset_id)
    REFERENCES core.prediction (organization_id, id, media_asset_id) ON DELETE RESTRICT,
  CONSTRAINT human_review_media_fkey FOREIGN KEY (organization_id, media_asset_id)
    REFERENCES core.media_asset (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT human_review_added_has_no_prediction CHECK (
    (decision = 'added') = (prediction_id IS NULL)
  ),
  CONSTRAINT human_review_plain_decisions CHECK (
    decision NOT IN ('accepted', 'rejected')
    OR (corrected_label_code IS NULL AND corrected_payload IS NULL)
  ),
  CONSTRAINT human_review_correction_changes_something CHECK (
    decision <> 'corrected' OR corrected_label_code IS NOT NULL OR corrected_payload IS NOT NULL
  ),
  CONSTRAINT human_review_added_is_complete CHECK (
    decision <> 'added' OR (prediction_type IS NOT NULL AND corrected_label_code IS NOT NULL
      AND corrected_payload IS NOT NULL AND taxonomy_id IS NOT NULL AND taxonomy_version IS NOT NULL)
  ),
  CONSTRAINT human_review_type_only_when_added CHECK (
    (decision = 'added') = (prediction_type IS NOT NULL)
  )
);
CREATE INDEX human_review_prediction_idx ON core.human_review (organization_id, prediction_id, id)
  WHERE prediction_id IS NOT NULL;
CREATE INDEX human_review_media_idx ON core.human_review (organization_id, media_asset_id, id);
"""

_TRIGGERS = """
-- A model run may only be created for an open inspection (D-024). Runs as the
-- inserting role (core_app, under RLS); FOR SHARE blocks a concurrent status
-- change until this transaction ends.
CREATE FUNCTION core.model_run_requires_open_inspection() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
  inspection_status text;
BEGIN
  SELECT i.status INTO inspection_status
    FROM core.inspection i
   WHERE i.organization_id = NEW.organization_id AND i.id = NEW.inspection_id
     FOR SHARE;
  IF FOUND AND inspection_status <> 'open' THEN
    RAISE EXCEPTION 'inspection % is %, not open', NEW.inspection_id, inspection_status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;  -- a missing inspection is reported by the foreign key
END
$fn$;

-- Run rollup (DATA_FLOW.md §4.4): what was asked is fixed; terminal never changes.
CREATE FUNCTION core.model_run_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id
     OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.inspection_id IS DISTINCT FROM OLD.inspection_id
     OR NEW.context IS DISTINCT FROM OLD.context
     OR NEW.tasks IS DISTINCT FROM OLD.tasks
     OR NEW.options IS DISTINCT FROM OLD.options
     OR NEW.retry_of_model_run_id IS DISTINCT FROM OLD.retry_of_model_run_id
     OR NEW.adapter IS DISTINCT FROM OLD.adapter
     OR NEW.source IS DISTINCT FROM OLD.source
     OR NEW.contract_version IS DISTINCT FROM OLD.contract_version
     OR NEW.model_name IS DISTINCT FROM OLD.model_name
     OR NEW.model_version IS DISTINCT FROM OLD.model_version
     OR NEW.taxonomy_id IS DISTINCT FROM OLD.taxonomy_id
     OR NEW.taxonomy_version IS DISTINCT FROM OLD.taxonomy_version
     OR NEW.input_count IS DISTINCT FROM OLD.input_count
     OR NEW.requested_by IS DISTINCT FROM OLD.requested_by
     OR NEW.queued_at IS DISTINCT FROM OLD.queued_at THEN
    RAISE EXCEPTION 'a model run''s request is fixed' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF OLD.status IN ('succeeded', 'partially_succeeded', 'failed', 'cancelled') THEN
    RAISE EXCEPTION 'model run % is % and cannot change', OLD.id, OLD.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF OLD.cancel_requested_at IS NOT NULL
     AND NEW.cancel_requested_at IS DISTINCT FROM OLD.cancel_requested_at THEN
    RAISE EXCEPTION 'a cancellation request is fixed' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF OLD.status = 'running' AND NEW.status = 'queued' THEN
    RAISE EXCEPTION 'model run % cannot move from running to queued', OLD.id
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;
END
$fn$;

CREATE FUNCTION core.model_run_chunk_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id
     OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.model_run_id IS DISTINCT FROM OLD.model_run_id
     OR NEW.sequence_no IS DISTINCT FROM OLD.sequence_no
     OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
     OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'a chunk''s request identity is fixed' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF OLD.status IN ('completed', 'failed', 'cancelled') THEN
    RAISE EXCEPTION 'chunk % is % and cannot change', OLD.id, OLD.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF NOT ((OLD.status = 'pending'
           AND NEW.status IN ('pending', 'in_progress', 'failed', 'cancelled'))
          OR (OLD.status = 'in_progress'
              AND NEW.status IN ('in_progress', 'completed', 'failed', 'cancelled'))) THEN
    RAISE EXCEPTION 'chunk % cannot move from % to %', OLD.id, OLD.status, NEW.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF OLD.submitted_at IS NOT NULL AND NEW.submitted_at IS DISTINCT FROM OLD.submitted_at THEN
    RAISE EXCEPTION 'a chunk''s submission time is fixed' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END
$fn$;

CREATE FUNCTION core.model_run_input_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id
     OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.model_run_id IS DISTINCT FROM OLD.model_run_id
     OR NEW.model_run_chunk_id IS DISTINCT FROM OLD.model_run_chunk_id
     OR NEW.inspection_id IS DISTINCT FROM OLD.inspection_id
     OR NEW.media_asset_id IS DISTINCT FROM OLD.media_asset_id
     OR NEW.ordinal IS DISTINCT FROM OLD.ordinal
     OR NEW.rendition_key IS DISTINCT FROM OLD.rendition_key
     OR NEW.rendition_sha256 IS DISTINCT FROM OLD.rendition_sha256
     OR NEW.rendition_width IS DISTINCT FROM OLD.rendition_width
     OR NEW.rendition_height IS DISTINCT FROM OLD.rendition_height
     OR NEW.preprocessing_version IS DISTINCT FROM OLD.preprocessing_version THEN
    RAISE EXCEPTION 'a model-run input''s membership is fixed'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF OLD.status <> 'pending' THEN
    RAISE EXCEPTION 'input % is % and cannot change', OLD.id, OLD.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;
END
$fn$;

REVOKE ALL ON FUNCTION core.model_run_requires_open_inspection() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.model_run_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.model_run_chunk_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.model_run_input_guard() FROM PUBLIC;

CREATE TRIGGER model_run_requires_open_inspection BEFORE INSERT ON core.model_run
  FOR EACH ROW EXECUTE FUNCTION core.model_run_requires_open_inspection();
CREATE TRIGGER model_run_guard BEFORE UPDATE ON core.model_run
  FOR EACH ROW EXECUTE FUNCTION core.model_run_guard();
CREATE TRIGGER model_run_chunk_guard BEFORE UPDATE ON core.model_run_chunk
  FOR EACH ROW EXECUTE FUNCTION core.model_run_chunk_guard();
CREATE TRIGGER model_run_input_guard BEFORE UPDATE ON core.model_run_input
  FOR EACH ROW EXECUTE FUNCTION core.model_run_input_guard();
"""

INFERENCE_TABLES = ("model_run", "model_run_chunk", "model_run_input", "prediction", "human_review")
APPEND_ONLY = ("prediction", "human_review")

_NO_DELETE = "\n".join(
    f"CREATE TRIGGER {t}_no_delete BEFORE DELETE ON core.{t}\n"
    "  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();\n"
    f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON core.{t}\n"
    "  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();"
    for t in INFERENCE_TABLES
) + "\n" + "\n".join(
    f"CREATE TRIGGER {t}_no_update BEFORE UPDATE ON core.{t}\n"
    "  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();"
    for t in APPEND_ONLY
)

_TENANT = "organization_id = core.current_org_id()"

_RLS = "\n".join(
    f"ALTER TABLE core.{t} ENABLE ROW LEVEL SECURITY;\n"
    f"ALTER TABLE core.{t} FORCE ROW LEVEL SECURITY;\n"
    f"CREATE POLICY tenant_isolation ON core.{t} TO core_app\n"
    f"  USING ({_TENANT}) WITH CHECK ({_TENANT});"
    for t in INFERENCE_TABLES
)

# core_app: SELECT and INSERT; UPDATE only on state columns; nothing more on
# the append-only tables.
_GRANTS = """
GRANT SELECT, INSERT ON core.model_run, core.model_run_chunk, core.model_run_input,
  core.prediction, core.human_review TO core_app;
GRANT UPDATE (status, cancel_requested_at, error_code, started_at, finished_at)
  ON core.model_run TO core_app;
GRANT UPDATE (status, submitted_at, finalized_execution_id, raw_result_key, error_code,
              started_at, finished_at)
  ON core.model_run_chunk TO core_app;
GRANT UPDATE (status, error_code, error_retryable, finished_at) ON core.model_run_input TO core_app;
"""

_JOB = f"""
SET ROLE core_job_claimer;
DROP FUNCTION {_CLAIM_SIGNATURE};
RESET ROLE;

ALTER TABLE core.job ADD COLUMN model_run_chunk_id uuid;
ALTER TABLE core.job ADD CONSTRAINT job_model_run_chunk_fkey
  FOREIGN KEY (organization_id, model_run_chunk_id)
  REFERENCES core.model_run_chunk (organization_id, id) ON DELETE RESTRICT;
ALTER TABLE core.job DROP CONSTRAINT job_kind_check;
ALTER TABLE core.job ADD CONSTRAINT job_kind_check CHECK (kind IN ({_KINDS_SQL}));
ALTER TABLE core.job DROP CONSTRAINT job_target_matches_kind;
ALTER TABLE core.job ADD CONSTRAINT job_target_matches_kind CHECK (
  (kind IN ({_OLD_KINDS_SQL}) AND media_asset_id IS NOT NULL AND model_run_chunk_id IS NULL)
  OR (kind = 'inference_chunk' AND model_run_chunk_id IS NOT NULL AND media_asset_id IS NULL)
);
-- One job per chunk.
CREATE UNIQUE INDEX job_model_run_chunk_key ON core.job (organization_id, model_run_chunk_id)
  WHERE model_run_chunk_id IS NOT NULL;

GRANT SELECT (model_run_chunk_id) ON core.job TO core_job_claimer;
GRANT INSERT (model_run_chunk_id) ON core.job TO core_app;

{_JOB_GUARD}

{_CLAIM_FUNCTION}
{_hand_over_claim_function()}
"""

_DOWNGRADE = f"""
SET ROLE core_job_claimer;
DROP FUNCTION {_CLAIM_SIGNATURE};
RESET ROLE;
{_JOB_GUARD_RESTORE}
DROP INDEX core.job_model_run_chunk_key;
ALTER TABLE core.job DROP CONSTRAINT job_target_matches_kind;
ALTER TABLE core.job DROP CONSTRAINT job_kind_check;
ALTER TABLE core.job DROP CONSTRAINT job_model_run_chunk_fkey;
ALTER TABLE core.job DROP COLUMN model_run_chunk_id;
ALTER TABLE core.job ADD CONSTRAINT job_kind_check CHECK (kind IN ({_OLD_KINDS_SQL}));
ALTER TABLE core.job ADD CONSTRAINT job_target_matches_kind CHECK (
    kind IN ({_OLD_KINDS_SQL}) AND media_asset_id IS NOT NULL
  );
{_CLAIM_FUNCTION_0004}
{_hand_over_claim_function()}
DROP TABLE core.human_review;
DROP TABLE core.prediction;
DROP TABLE core.model_run_input;
DROP TABLE core.model_run_chunk;
DROP TABLE core.model_run;
DROP FUNCTION core.model_run_input_guard();
DROP FUNCTION core.model_run_chunk_guard();
DROP FUNCTION core.model_run_guard();
DROP FUNCTION core.model_run_requires_open_inspection();
REVOKE UPDATE (rendition_version) ON core.media_asset FROM core_app;
ALTER TABLE core.media_asset DROP CONSTRAINT media_asset_inspection_id_key;
ALTER TABLE core.media_asset DROP CONSTRAINT media_asset_rendition_versioned;
ALTER TABLE core.media_asset DROP COLUMN rendition_version;
"""


def _execute_script(sql: str) -> None:
    """Run a multi-statement script in the migration's transaction (see 0001)."""
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    for block in (_PREREQUISITE, _MEDIA, _TABLES, _TRIGGERS, _NO_DELETE, _RLS, _GRANTS, _JOB):
        _execute_script(block)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
