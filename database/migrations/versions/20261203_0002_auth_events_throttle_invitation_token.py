"""Authentication: auth_event, auth_throttle and token-scoped invitation lookup.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03

Phase 1.1 Task 04 (D-023).

* ``auth_event`` (global, append-only): sign-in, sign-out and throttling
  events. They are not tenant events, so they cannot go in ``audit_event``,
  whose ``organization_id`` is required. ``core_app`` may only INSERT.
* ``auth_throttle`` (global): login attempt counters per account and per
  client IP, keyed by SHA-256 so no raw e-mail address or IP is stored there.
* ``invitation_by_token`` (SELECT policy on ``invitation``): when a
  transaction sets ``app.invitation_token_hash``, exactly the invitation with
  that token hash becomes visible to ``core_app``, and nothing else. This is
  how an invitee, who has no tenant context yet, finds their invitation. The
  database, not an application WHERE clause, limits what is visible.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPGRADE = """
CREATE FUNCTION core.current_invitation_token_hash() RETURNS bytea
  LANGUAGE sql STABLE PARALLEL SAFE
  RETURN pg_catalog.decode(
    NULLIF(pg_catalog.current_setting('app.invitation_token_hash', true), ''), 'hex');
REVOKE ALL ON FUNCTION core.current_invitation_token_hash() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.current_invitation_token_hash() TO core_app;

CREATE POLICY invitation_by_token ON core.invitation FOR SELECT TO core_app
  USING (token_hash = core.current_invitation_token_hash());

CREATE TABLE core.auth_event (
  id          uuid PRIMARY KEY DEFAULT uuidv7(),
  event       text NOT NULL CHECK (event IN (
                'login_succeeded', 'login_failed', 'login_throttled', 'logout')),
  user_id     uuid REFERENCES core."user" (id) ON DELETE RESTRICT,  -- NULL: unknown account
  ip          inet,
  user_agent  text CHECK (pg_catalog.length(user_agent) <= 512),
  request_id  text CHECK (pg_catalog.length(request_id) <= 128),
  occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auth_event_user_idx ON core.auth_event (user_id, occurred_at);
CREATE INDEX auth_event_occurred_idx ON core.auth_event (occurred_at);
CREATE TRIGGER auth_event_append_only
  BEFORE UPDATE OR DELETE ON core.auth_event
  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();
CREATE TRIGGER auth_event_no_truncate
  BEFORE TRUNCATE ON core.auth_event
  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();

CREATE TABLE core.auth_throttle (
  key_hash          bytea PRIMARY KEY CHECK (pg_catalog.octet_length(key_hash) = 32),
  scope             text NOT NULL CHECK (scope IN ('account', 'ip')),
  window_started_at timestamptz NOT NULL DEFAULT now(),
  attempts          integer NOT NULL DEFAULT 0 CHECK (attempts >= 0)
);
CREATE INDEX auth_throttle_window_idx ON core.auth_throttle (window_started_at);

GRANT INSERT ON core.auth_event TO core_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON core.auth_throttle TO core_app;
"""

_DOWNGRADE = """
DROP TABLE core.auth_throttle;
DROP TABLE core.auth_event;
DROP POLICY invitation_by_token ON core.invitation;
DROP FUNCTION core.current_invitation_token_hash();
"""


def _execute_script(sql: str) -> None:
    """Run a multi-statement script in the migration's transaction (see 0001)."""
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    _execute_script(_UPGRADE)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
