"""Video frame extraction metadata and ``video_frames`` job kind (UX-4).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-06

Extends ``core.media_asset`` with parent/timestamp linkage for extracted video
frames (``parent_media_id``, ``frame_index``, ``frame_timestamp_ms``) and extends
``core.job`` / ``core.claim_next_job`` to accept ``video_frames`` jobs.
Existing FORCE RLS policies and ``core_app`` privileges remain intact.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_MEDIA_KINDS = "'media_pending_expiry', 'media_rendition'"
_NEW_MEDIA_KINDS = "'media_pending_expiry', 'media_rendition', 'video_frames'"
_OLD_KINDS = f"{_OLD_MEDIA_KINDS}, 'inference_chunk'"
_NEW_KINDS = f"{_NEW_MEDIA_KINDS}, 'inference_chunk'"
_CLAIM_SIGNATURE = "core.claim_next_job(text, text[], integer)"


def _claim_function(kinds_sql: str) -> str:
    return f"""CREATE FUNCTION core.claim_next_job(
  p_worker_id text, p_kinds text[], p_lease_seconds integer
)
RETURNS TABLE (
  job_id uuid, organization_id uuid, kind text, media_asset_id uuid,
  model_run_chunk_id uuid,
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
     OR NOT (p_kinds OPERATOR(pg_catalog.<@) ARRAY[{kinds_sql}]::text[]) THEN
    RAISE EXCEPTION 'invalid job kinds' USING ERRCODE = 'invalid_parameter_value';
  END IF;
  IF p_lease_seconds IS NULL OR p_lease_seconds NOT BETWEEN 30 AND 3600 THEN
    RAISE EXCEPTION 'lease must be 30 to 3600 seconds' USING ERRCODE = 'invalid_parameter_value';
  END IF;

  LOOP
    SELECT j.id, j.organization_id, j.kind, j.status, j.attempts, j.max_attempts,
           j.current_execution_id, j.media_asset_id, j.model_run_chunk_id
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
    model_run_chunk_id := v_job.model_run_chunk_id;
    execution_id := v_execution;
    attempt_no := v_job.attempts + 1;
    lease_expires_at := v_expires;
    RETURN NEXT;
    RETURN;
  END LOOP;
END
$fn$;
REVOKE ALL ON FUNCTION {_CLAIM_SIGNATURE} FROM PUBLIC;
GRANT EXECUTE ON FUNCTION {_CLAIM_SIGNATURE} TO core_app;
GRANT CREATE ON SCHEMA core TO core_job_claimer;
ALTER FUNCTION {_CLAIM_SIGNATURE} OWNER TO core_job_claimer;
REVOKE CREATE ON SCHEMA core FROM core_job_claimer;
"""


_OPEN_INSPECTION_WITH_FRAMES = """
CREATE OR REPLACE FUNCTION core.media_asset_requires_open_inspection() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
  inspection_status text;
BEGIN
  IF NEW.inspection_id IS NULL OR NEW.parent_media_id IS NOT NULL THEN
    RETURN NEW;
  END IF;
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
"""


_OPEN_INSPECTION_RESTORE = """
CREATE OR REPLACE FUNCTION core.media_asset_requires_open_inspection() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
  inspection_status text;
BEGIN
  IF NEW.inspection_id IS NULL THEN
    RETURN NEW;
  END IF;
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
"""


def _execute_script(sql: str) -> None:
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    _execute_script(f"""
ALTER TABLE core.media_asset
  ADD COLUMN parent_media_id uuid,
  ADD COLUMN frame_index integer CHECK (frame_index >= 0),
  ADD COLUMN frame_timestamp_ms integer CHECK (frame_timestamp_ms >= 0);

ALTER TABLE core.media_asset
  ADD CONSTRAINT media_asset_parent_frame_fkey
    FOREIGN KEY (organization_id, inspection_id, parent_media_id)
    REFERENCES core.media_asset (organization_id, inspection_id, id) ON DELETE RESTRICT,
  ADD CONSTRAINT media_asset_frame_fields_complete CHECK (
    (parent_media_id IS NULL) = (frame_index IS NULL)
    AND (parent_media_id IS NULL) = (frame_timestamp_ms IS NULL)
  ),
  ADD CONSTRAINT media_asset_frame_is_image CHECK (
    parent_media_id IS NULL OR (kind = 'image' AND inspection_id IS NOT NULL)
  );

CREATE UNIQUE INDEX media_asset_parent_frame_idx
  ON core.media_asset (organization_id, parent_media_id, frame_index)
  WHERE parent_media_id IS NOT NULL;
CREATE INDEX media_asset_parent_idx
  ON core.media_asset (organization_id, parent_media_id)
  WHERE parent_media_id IS NOT NULL;

{_OPEN_INSPECTION_WITH_FRAMES}

SET ROLE core_job_claimer;
DROP FUNCTION {_CLAIM_SIGNATURE};
RESET ROLE;

ALTER TABLE core.job DROP CONSTRAINT job_kind_check;
ALTER TABLE core.job ADD CONSTRAINT job_kind_check CHECK (kind IN ({_NEW_KINDS}));
ALTER TABLE core.job DROP CONSTRAINT job_target_matches_kind;
ALTER TABLE core.job ADD CONSTRAINT job_target_matches_kind CHECK (
  (kind IN ({_NEW_MEDIA_KINDS}) AND media_asset_id IS NOT NULL AND model_run_chunk_id IS NULL)
  OR (kind = 'inference_chunk' AND model_run_chunk_id IS NOT NULL AND media_asset_id IS NULL)
);

{_claim_function(_NEW_KINDS)}
""")


def downgrade() -> None:
    _execute_script(f"""
SET ROLE core_job_claimer;
DROP FUNCTION {_CLAIM_SIGNATURE};
RESET ROLE;

ALTER TABLE core.job DROP CONSTRAINT job_target_matches_kind;
ALTER TABLE core.job DROP CONSTRAINT job_kind_check;
ALTER TABLE core.job ADD CONSTRAINT job_kind_check CHECK (kind IN ({_OLD_KINDS}));
ALTER TABLE core.job ADD CONSTRAINT job_target_matches_kind CHECK (
  (kind IN ({_OLD_MEDIA_KINDS}) AND media_asset_id IS NOT NULL AND model_run_chunk_id IS NULL)
  OR (kind = 'inference_chunk' AND model_run_chunk_id IS NOT NULL AND media_asset_id IS NULL)
);

{_claim_function(_OLD_KINDS)}

{_OPEN_INSPECTION_RESTORE}

DROP INDEX core.media_asset_parent_idx;
DROP INDEX core.media_asset_parent_frame_idx;
ALTER TABLE core.media_asset
  DROP CONSTRAINT media_asset_frame_is_image,
  DROP CONSTRAINT media_asset_frame_fields_complete,
  DROP CONSTRAINT media_asset_parent_frame_fkey,
  DROP COLUMN frame_timestamp_ms,
  DROP COLUMN frame_index,
  DROP COLUMN parent_media_id;
""")
