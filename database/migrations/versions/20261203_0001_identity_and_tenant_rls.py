"""Identity tables, audit, idempotency and tenant row-level security.

Revision ID: 0001
Revises:
Create Date: 2026-12-03

Phase 1.1 Task 03. Tables: organization, user, session, membership,
invitation, audit_event, idempotency_key (DATABASE.md §4.1, §4.7).

Security model (AUTH_AND_ACCESS_CONTROL.md §5):

* Every table is owned by ``core_migrator`` (the migration identity).
* Tenant tables have RLS **enabled and forced**. Policies apply to ``core_app``
  and compare with ``core.current_org_id()``, which is NULL (no rows) when no
  tenant context is set. ``organization`` is keyed on ``id``; ``membership``
  also exposes the current user's own rows.
* ``user`` and ``session`` are global (no tenant RLS) and are reached only by
  authentication code.
* ``core_app`` receives only the privileges listed in ``_GRANTS``. It has no
  UPDATE, DELETE or TRUNCATE on ``audit_event``, and a trigger rejects those
  for every other role too.
* Cross-tenant references are impossible through composite foreign keys
  ``(organization_id, x_id)``; foreign-key checks ignore RLS.

The downgrade removes everything this revision created, including the
``core_app`` schema grant. It never drops roles or the ``core`` schema: those
belong to the bootstrap (``python -m app.admin.bootstrap``).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Lower-case, trimmed e-mail address (DATABASE.md §4.1: replaces citext).
_EMAIL_CHECK = (
    "email = pg_catalog.lower(email) AND email = pg_catalog.btrim(email) "
    "AND pg_catalog.length(email) BETWEEN 3 AND 320 AND email ~ '^[^@\\s]+@[^@\\s]+$'"
)

_HELPERS = """
CREATE FUNCTION core.current_org_id() RETURNS uuid
  LANGUAGE sql STABLE PARALLEL SAFE
  RETURN NULLIF(pg_catalog.current_setting('app.org_id', true), '')::uuid;

CREATE FUNCTION core.current_user_id() RETURNS uuid
  LANGUAGE sql STABLE PARALLEL SAFE
  RETURN NULLIF(pg_catalog.current_setting('app.user_id', true), '')::uuid;

CREATE FUNCTION core.reject_append_only_change() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  RAISE EXCEPTION '% on %.% is not allowed: the table is append-only',
    TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME
    USING ERRCODE = 'insufficient_privilege';
END
$fn$;

REVOKE ALL ON FUNCTION core.current_org_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.current_user_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.reject_append_only_change() FROM PUBLIC;
"""

_TABLES = f"""
CREATE TABLE core.organization (
  id          uuid PRIMARY KEY DEFAULT uuidv7(),
  name        text NOT NULL CHECK (pg_catalog.length(pg_catalog.btrim(name)) BETWEEN 1 AND 200),
  slug        text NOT NULL CHECK (slug ~ '^[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?$'),
  kind        text NOT NULL
              CHECK (kind IN ('recovery_facility', 'contractor', 'developer', 'other')),
  settings    jsonb NOT NULL
              DEFAULT '{{"allow_training_export": false, "store_gps": false}}'::jsonb
              CHECK (jsonb_typeof(settings) = 'object'),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  archived_at timestamptz,
  CONSTRAINT organization_slug_key UNIQUE (slug)
);

CREATE TABLE core."user" (
  id                uuid PRIMARY KEY DEFAULT uuidv7(),
  email             text NOT NULL CONSTRAINT user_email_normalized CHECK ({_EMAIL_CHECK}),
  display_name      text NOT NULL
                    CHECK (pg_catalog.length(pg_catalog.btrim(display_name)) BETWEEN 1 AND 200),
  password_hash     text,
  is_platform_admin boolean NOT NULL DEFAULT false,
  last_login_at     timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  disabled_at       timestamptz,
  CONSTRAINT user_email_key UNIQUE (email)
);

CREATE TABLE core.session (
  id           uuid PRIMARY KEY DEFAULT uuidv7(),
  user_id      uuid NOT NULL REFERENCES core."user" (id) ON DELETE RESTRICT,
  -- SHA-256 of the opaque cookie token; the token itself is never stored.
  token_hash   bytea NOT NULL CHECK (pg_catalog.octet_length(token_hash) = 32),
  created_at   timestamptz NOT NULL DEFAULT now(),
  expires_at   timestamptz NOT NULL,
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  ip           inet,
  user_agent   text CHECK (pg_catalog.length(user_agent) <= 512),
  CONSTRAINT session_token_hash_key UNIQUE (token_hash),
  CONSTRAINT session_expiry_after_creation CHECK (expires_at > created_at)
);
CREATE INDEX session_user_id_idx ON core.session (user_id);
CREATE INDEX session_expires_at_idx ON core.session (expires_at);

CREATE TABLE core.membership (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  user_id         uuid NOT NULL REFERENCES core."user" (id) ON DELETE RESTRICT,
  role            text NOT NULL
                  CHECK (role IN ('org_admin', 'project_manager', 'operator', 'reviewer', 'viewer')),
  status          text NOT NULL DEFAULT 'invited'
                  CHECK (status IN ('invited', 'active', 'revoked')),
  invited_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT membership_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT membership_org_user_key UNIQUE (organization_id, user_id)
);
CREATE INDEX membership_user_id_idx ON core.membership (user_id);

CREATE TABLE core.invitation (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL,
  membership_id   uuid NOT NULL,
  email           text NOT NULL CONSTRAINT invitation_email_normalized CHECK ({_EMAIL_CHECK}),
  -- SHA-256 of the single-use token; the token itself is never stored.
  token_hash      bytea NOT NULL CHECK (pg_catalog.octet_length(token_hash) = 32),
  invited_by      uuid NOT NULL REFERENCES core."user" (id) ON DELETE RESTRICT,
  created_at      timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL,
  accepted_at     timestamptz,
  revoked_at      timestamptz,
  CONSTRAINT invitation_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT invitation_token_hash_key UNIQUE (token_hash),
  CONSTRAINT invitation_membership_fkey FOREIGN KEY (organization_id, membership_id)
    REFERENCES core.membership (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT invitation_expiry_after_creation CHECK (expires_at > created_at),
  CONSTRAINT invitation_single_outcome CHECK (accepted_at IS NULL OR revoked_at IS NULL)
);
-- At most one open invitation per membership.
CREATE UNIQUE INDEX invitation_open_per_membership_key ON core.invitation (organization_id, membership_id)
  WHERE accepted_at IS NULL AND revoked_at IS NULL;

CREATE TABLE core.audit_event (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  actor_user_id   uuid REFERENCES core."user" (id) ON DELETE RESTRICT,  -- NULL: system
  action          text NOT NULL CHECK (action ~ '^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$'),
  entity_type     text NOT NULL CHECK (entity_type ~ '^[a-z][a-z0-9_]*$'),
  entity_id       uuid,
  changes         jsonb NOT NULL DEFAULT '{{}}'::jsonb CHECK (jsonb_typeof(changes) = 'object'),
  request_id      text CHECK (pg_catalog.length(request_id) <= 128),
  occurred_at     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT audit_event_org_id_key UNIQUE (organization_id, id)
);
CREATE INDEX audit_event_entity_idx ON core.audit_event (organization_id, entity_type, entity_id);
CREATE INDEX audit_event_occurred_idx ON core.audit_event (organization_id, occurred_at);
CREATE TRIGGER audit_event_append_only
  BEFORE UPDATE OR DELETE ON core.audit_event
  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();
CREATE TRIGGER audit_event_no_truncate
  BEFORE TRUNCATE ON core.audit_event
  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();

CREATE TABLE core.idempotency_key (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL,
  user_id         uuid NOT NULL,
  key             text NOT NULL CHECK (pg_catalog.length(key) BETWEEN 1 AND 255),
  -- SHA-256 of the canonical request (method, path, body).
  request_hash    bytea NOT NULL CHECK (pg_catalog.octet_length(request_hash) = 32),
  response_status smallint CHECK (response_status BETWEEN 100 AND 599),
  response_body   jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL DEFAULT now() + interval '24 hours',
  CONSTRAINT idempotency_key_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT idempotency_key_scope_key UNIQUE (organization_id, user_id, key),
  -- The key belongs to a member of the same organisation.
  CONSTRAINT idempotency_key_membership_fkey FOREIGN KEY (organization_id, user_id)
    REFERENCES core.membership (organization_id, user_id) ON DELETE RESTRICT
);
CREATE INDEX idempotency_key_expires_at_idx ON core.idempotency_key (expires_at);
"""

_TENANT = "organization_id = core.current_org_id()"

_RLS = f"""
ALTER TABLE core.organization ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.organization FORCE ROW LEVEL SECURITY;
CREATE POLICY organization_select ON core.organization FOR SELECT TO core_app
  USING (
    id = core.current_org_id()
    OR EXISTS (
      SELECT 1 FROM core.membership m
      WHERE m.organization_id = organization.id
        AND m.user_id = core.current_user_id()
        AND m.status = 'active'
    )
  );
CREATE POLICY organization_insert ON core.organization FOR INSERT TO core_app
  WITH CHECK (id = core.current_org_id());
CREATE POLICY organization_update ON core.organization FOR UPDATE TO core_app
  USING (id = core.current_org_id())
  WITH CHECK (id = core.current_org_id());

ALTER TABLE core.membership ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.membership FORCE ROW LEVEL SECURITY;
CREATE POLICY membership_select ON core.membership FOR SELECT TO core_app
  USING ({_TENANT} OR user_id = core.current_user_id());
CREATE POLICY membership_insert ON core.membership FOR INSERT TO core_app
  WITH CHECK ({_TENANT});
CREATE POLICY membership_update ON core.membership FOR UPDATE TO core_app
  USING ({_TENANT}) WITH CHECK ({_TENANT});

ALTER TABLE core.invitation ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.invitation FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON core.invitation TO core_app
  USING ({_TENANT}) WITH CHECK ({_TENANT});

ALTER TABLE core.audit_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.audit_event FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON core.audit_event TO core_app
  USING ({_TENANT}) WITH CHECK ({_TENANT});

ALTER TABLE core.idempotency_key ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.idempotency_key FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON core.idempotency_key TO core_app
  USING ({_TENANT}) WITH CHECK ({_TENANT});
"""

# Everything core_app may do. Nothing else is granted: no DELETE on tenant
# tables (records are archived), nothing at all on core.alembic_version.
_GRANTS = """
GRANT USAGE ON SCHEMA core TO core_app;
GRANT EXECUTE ON FUNCTION core.current_org_id(), core.current_user_id() TO core_app;

GRANT SELECT, INSERT, UPDATE ON core.organization TO core_app;

GRANT SELECT ON core."user" TO core_app;
GRANT INSERT (id, email, display_name, password_hash, last_login_at,
              created_at, updated_at, disabled_at) ON core."user" TO core_app;
GRANT UPDATE (email, display_name, password_hash, last_login_at, updated_at, disabled_at)
  ON core."user" TO core_app;

GRANT SELECT, INSERT, UPDATE, DELETE ON core.session TO core_app;
GRANT SELECT, INSERT, UPDATE ON core.membership TO core_app;
GRANT SELECT, INSERT, UPDATE ON core.invitation TO core_app;
GRANT SELECT, INSERT ON core.audit_event TO core_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON core.idempotency_key TO core_app;
"""

_DOWNGRADE = """
-- organization_select reads core.membership, so it must go before that table.
DROP POLICY organization_select ON core.organization;
DROP TABLE core.idempotency_key;
DROP TABLE core.audit_event;
DROP TABLE core.invitation;
DROP TABLE core.membership;
DROP TABLE core.session;
DROP TABLE core."user";
DROP TABLE core.organization;
DROP FUNCTION core.reject_append_only_change();
DROP FUNCTION core.current_user_id();
DROP FUNCTION core.current_org_id();
REVOKE USAGE ON SCHEMA core FROM core_app;
"""


def _execute_script(sql: str) -> None:
    """Run a multi-statement SQL script inside the migration's transaction.

    ``op.execute`` would use an asyncpg prepared statement, which accepts one
    statement only; the driver's simple-query protocol accepts a script.
    """
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    for block in (_HELPERS, _TABLES, _RLS, _GRANTS):
        _execute_script(block)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
