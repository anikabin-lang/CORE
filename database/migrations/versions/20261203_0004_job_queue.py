"""Job queue: job, job_execution and the cross-organisation claim function.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03

Phase 1.1 Task 06 (DATABASE.md §4.5, DATA_FLOW.md §4.1-4.2 and §6,
AUTH_AND_ACCESS_CONTROL.md §5.2-5.5, D-010, D-025).

* ``job``: one queue row per unit of work, owned by an organisation. Targets
  are typed foreign keys (``media_asset_id`` now; Task 08 adds
  ``model_run_chunk_id`` and extends the kind CHECK). Status follows the
  documented state machine, enforced by a trigger; terminal states never
  reopen.
* ``job_execution``: one row per claim. Its ``id`` is the fencing token: only
  the execution named by ``job.current_execution_id`` (while the job is
  ``running``) may heartbeat or finalise. Executions only ever move from
  ``running`` to a final outcome.
* ``core.claim_next_job``: SECURITY DEFINER, owned by ``core_job_claimer``
  (NOLOGIN, NOINHERIT, NOBYPASSRLS, owns nothing else). It sees queue rows of
  every organisation only through RLS policies written for that role on these
  two tables, limited to unfinished rows, and has no privilege on any other
  table. ``core_app`` may EXECUTE it; nobody else.
* Only the claim function can start an execution: ``core_app`` has no INSERT
  on ``job_execution``, inserts jobs only through column grants (so a new job
  is always ``queued`` with no attempts), and a trigger refuses any move into
  ``running`` (or a new current execution) by any role but the claimer.

Prerequisite: the bootstrap (``python -m app.admin.bootstrap``) must have
made ``core_migrator`` a member of ``core_job_claimer`` WITH INHERIT FALSE,
SET TRUE. Handing the function over needs SET; dropping it (downgrade, or a
later migration changing its signature) needs ``SET ROLE core_job_claimer``.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Job kinds in this revision. A new kind is a migration: a typed target
# column, the CHECKs below, and a new claim function accepting it.
KINDS = ("media_pending_expiry", "media_rendition")
_KINDS_SQL = ", ".join(f"'{k}'" for k in KINDS)
_CLAIM_SIGNATURE = "core.claim_next_job(text, text[], integer)"

_PREREQUISITE = """
DO $check$
BEGIN
  IF NOT pg_catalog.pg_has_role(current_user, 'core_job_claimer', 'SET') THEN
    RAISE EXCEPTION 'core_migrator cannot SET ROLE core_job_claimer'
      USING HINT = 'Run the bootstrap first: uv run python -m app.admin.bootstrap';
  END IF;
  IF pg_catalog.pg_has_role(current_user, 'core_job_claimer', 'USAGE') THEN
    RAISE EXCEPTION 'core_migrator inherits core_job_claimer; it must not'
      USING HINT = 'Run the bootstrap again to correct the membership';
  END IF;
END
$check$;
"""

_TABLES = f"""
CREATE TABLE core.job (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  kind            text NOT NULL CHECK (kind IN ({_KINDS_SQL})),
  -- Typed target (no target_type/target_id pair).
  media_asset_id  uuid,
  status          text NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
  available_at    timestamptz NOT NULL DEFAULT now(),
  attempts        integer NOT NULL DEFAULT 0,
  max_attempts    integer NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 20),
  current_execution_id uuid,
  lease_expires_at timestamptz,
  last_error_code text CHECK (last_error_code ~ '^[a-z][a-z0-9_]{{0,63}}$'),
  last_error_detail text CHECK (pg_catalog.length(last_error_detail) <= 500),
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  finished_at     timestamptz,
  CONSTRAINT job_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT job_media_asset_fkey FOREIGN KEY (organization_id, media_asset_id)
    REFERENCES core.media_asset (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT job_target_matches_kind CHECK (
    kind IN ({_KINDS_SQL}) AND media_asset_id IS NOT NULL
  ),
  CONSTRAINT job_attempts_in_range CHECK (attempts BETWEEN 0 AND max_attempts),
  CONSTRAINT job_lease_iff_running CHECK (
    (status = 'running') = (current_execution_id IS NOT NULL AND lease_expires_at IS NOT NULL)
  ),
  CONSTRAINT job_finished_iff_final CHECK (
    (status IN ('succeeded', 'failed', 'cancelled')) = (finished_at IS NOT NULL)
  )
);
-- One job of each media kind per asset.
CREATE UNIQUE INDEX job_media_kind_key ON core.job (organization_id, kind, media_asset_id)
  WHERE media_asset_id IS NOT NULL;
-- What the claim function scans.
CREATE INDEX job_claimable_idx ON core.job (available_at, id)
  WHERE status IN ('queued', 'running');
CREATE INDEX job_lease_idx ON core.job (lease_expires_at) WHERE status = 'running';

CREATE TABLE core.job_execution (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),  -- the fencing token
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  job_id          uuid NOT NULL,
  attempt_no      integer NOT NULL CHECK (attempt_no BETWEEN 1 AND 20),
  worker_id       text NOT NULL CHECK (pg_catalog.length(worker_id) BETWEEN 1 AND 200),
  status          text NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'succeeded', 'failed', 'lost', 'cancelled')),
  lease_seconds   integer NOT NULL CHECK (lease_seconds BETWEEN 30 AND 3600),
  started_at      timestamptz NOT NULL DEFAULT now(),
  heartbeat_at    timestamptz NOT NULL DEFAULT now(),
  finished_at     timestamptz,
  error_code      text CHECK (error_code ~ '^[a-z][a-z0-9_]{{0,63}}$'),
  error_detail    text CHECK (pg_catalog.length(error_detail) <= 500),
  CONSTRAINT job_execution_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT job_execution_job_id_key UNIQUE (organization_id, job_id, id),
  CONSTRAINT job_execution_attempt_key UNIQUE (job_id, attempt_no),
  CONSTRAINT job_execution_job_fkey FOREIGN KEY (organization_id, job_id)
    REFERENCES core.job (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT job_execution_finished_iff_final CHECK ((status = 'running') = (finished_at IS NULL))
);
CREATE INDEX job_execution_job_idx ON core.job_execution (organization_id, job_id);

-- The current execution is an execution of this job (same organisation).
ALTER TABLE core.job ADD CONSTRAINT job_current_execution_fkey
  FOREIGN KEY (organization_id, id, current_execution_id)
  REFERENCES core.job_execution (organization_id, job_id, id) ON DELETE RESTRICT;
"""

_TRIGGERS = """
-- Job state machine (DATA_FLOW.md §4.1). Terminal states never reopen; the
-- target never changes; only the claimer can start (or restart) an execution.
CREATE FUNCTION core.job_guard() RETURNS trigger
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

-- Executions are append-only apart from closing their own outcome once.
CREATE FUNCTION core.job_execution_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id
     OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.job_id IS DISTINCT FROM OLD.job_id
     OR NEW.attempt_no IS DISTINCT FROM OLD.attempt_no
     OR NEW.worker_id IS DISTINCT FROM OLD.worker_id
     OR NEW.lease_seconds IS DISTINCT FROM OLD.lease_seconds
     OR NEW.started_at IS DISTINCT FROM OLD.started_at THEN
    RAISE EXCEPTION 'an execution''s identity is fixed'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF OLD.status <> 'running' THEN
    RAISE EXCEPTION 'execution % is % and cannot change', OLD.id, OLD.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;
END
$fn$;

REVOKE ALL ON FUNCTION core.job_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.job_execution_guard() FROM PUBLIC;

CREATE TRIGGER job_guard BEFORE UPDATE ON core.job
  FOR EACH ROW EXECUTE FUNCTION core.job_guard();
CREATE TRIGGER job_no_delete BEFORE DELETE ON core.job
  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();
CREATE TRIGGER job_no_truncate BEFORE TRUNCATE ON core.job
  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();
CREATE TRIGGER job_execution_guard BEFORE UPDATE ON core.job_execution
  FOR EACH ROW EXECUTE FUNCTION core.job_execution_guard();
CREATE TRIGGER job_execution_no_delete BEFORE DELETE ON core.job_execution
  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();
CREATE TRIGGER job_execution_no_truncate BEFORE TRUNCATE ON core.job_execution
  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();
"""

_TENANT = "organization_id = core.current_org_id()"

_RLS = f"""
ALTER TABLE core.job ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.job FORCE ROW LEVEL SECURITY;
ALTER TABLE core.job_execution ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.job_execution FORCE ROW LEVEL SECURITY;

-- core_app: its own organisation only, like every tenant table.
CREATE POLICY tenant_isolation ON core.job TO core_app
  USING ({_TENANT}) WITH CHECK ({_TENANT});
CREATE POLICY tenant_isolation ON core.job_execution TO core_app
  USING ({_TENANT}) WITH CHECK ({_TENANT});

-- core_job_claimer (only ever active inside core.claim_next_job): every
-- organisation, but unfinished rows only, and only the moves the function makes.
-- An UPDATE whose WHERE reads the table must also leave a row its SELECT
-- policy shows, so the claimer also sees the rows it finished in its own
-- transaction (finished_at = now(), the transaction's start time) and no others.
CREATE POLICY claimer_select ON core.job FOR SELECT TO core_job_claimer
  USING (status IN ('queued', 'running') OR finished_at = pg_catalog.now());
CREATE POLICY claimer_update ON core.job FOR UPDATE TO core_job_claimer
  USING (status IN ('queued', 'running'))
  WITH CHECK (status IN ('running', 'failed'));
CREATE POLICY claimer_select ON core.job_execution FOR SELECT TO core_job_claimer
  USING (status = 'running' OR finished_at = pg_catalog.now());
CREATE POLICY claimer_insert ON core.job_execution FOR INSERT TO core_job_claimer
  WITH CHECK (status = 'running');
CREATE POLICY claimer_update ON core.job_execution FOR UPDATE TO core_job_claimer
  USING (status = 'running')
  WITH CHECK (status = 'lost');
"""

_CLAIM_FUNCTION = f"""
CREATE FUNCTION core.claim_next_job(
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
     OR NOT (p_kinds OPERATOR(pg_catalog.<@) ARRAY[{_KINDS_SQL}]::text[]) THEN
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

# Grants are set while core_migrator still owns the function; ownership then
# moves to core_job_claimer (which needs CREATE on the schema only for that
# moment). The ACL travels with the function.
_GRANTS = f"""
GRANT USAGE ON SCHEMA core TO core_job_claimer;

GRANT SELECT (id, organization_id, kind, media_asset_id, status, available_at, attempts,
              max_attempts, current_execution_id, lease_expires_at)
  ON core.job TO core_job_claimer;
GRANT UPDATE (status, attempts, current_execution_id, lease_expires_at, last_error_code,
              finished_at, updated_at)
  ON core.job TO core_job_claimer;
GRANT SELECT (id, organization_id, status) ON core.job_execution TO core_job_claimer;
GRANT INSERT (id, organization_id, job_id, attempt_no, worker_id, status, lease_seconds)
  ON core.job_execution TO core_job_claimer;
GRANT UPDATE (status, finished_at, error_code) ON core.job_execution TO core_job_claimer;

GRANT SELECT ON core.job, core.job_execution TO core_app;
GRANT INSERT (id, organization_id, kind, media_asset_id, available_at, max_attempts)
  ON core.job TO core_app;
GRANT UPDATE (status, available_at, current_execution_id, lease_expires_at, last_error_code,
              last_error_detail, finished_at, updated_at)
  ON core.job TO core_app;
GRANT UPDATE (status, heartbeat_at, finished_at, error_code, error_detail)
  ON core.job_execution TO core_app;

REVOKE ALL ON FUNCTION {_CLAIM_SIGNATURE} FROM PUBLIC;
GRANT EXECUTE ON FUNCTION {_CLAIM_SIGNATURE} TO core_app;

GRANT CREATE ON SCHEMA core TO core_job_claimer;
ALTER FUNCTION {_CLAIM_SIGNATURE} OWNER TO core_job_claimer;
REVOKE CREATE ON SCHEMA core FROM core_job_claimer;
"""

_DOWNGRADE = f"""
SET ROLE core_job_claimer;
DROP FUNCTION {_CLAIM_SIGNATURE};
RESET ROLE;
ALTER TABLE core.job DROP CONSTRAINT job_current_execution_fkey;
DROP TABLE core.job_execution;
DROP TABLE core.job;
DROP FUNCTION core.job_execution_guard();
DROP FUNCTION core.job_guard();
REVOKE USAGE ON SCHEMA core FROM core_job_claimer;
"""


def _execute_script(sql: str) -> None:
    """Run a multi-statement script in the migration's transaction (see 0001)."""
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    for block in (_PREREQUISITE, _TABLES, _TRIGGERS, _RLS, _CLAIM_FUNCTION, _GRANTS):
        _execute_script(block)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
