"""Public self-registration auth_event and auth_throttle constraints (D-047).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06

Extends ``core.auth_event`` (``auth_event_event_check``) and
``core.auth_throttle`` (``auth_throttle_scope_check``) to record public
self-registration outcomes and separate registration rate-limit buckets.
Existing tables, privileges and RLS policies are unchanged.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _replace_check(table: str, name: str, condition: str) -> None:
    op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
    op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition})")


def upgrade() -> None:
    _replace_check(
        "core.auth_event",
        "auth_event_event_check",
        "event IN ("
        "'login_succeeded', 'login_failed', 'login_throttled', 'logout', "
        "'register_succeeded', 'register_failed', 'register_throttled'"
        ")",
    )
    _replace_check(
        "core.auth_throttle",
        "auth_throttle_scope_check",
        "scope IN ('account', 'ip', 'register_ip', 'register_email')",
    )


def downgrade() -> None:
    # Fails, on purpose, if registration audit or throttle rows exist:
    # audit records are never rewritten or deleted on downgrade.
    _replace_check(
        "core.auth_throttle",
        "auth_throttle_scope_check",
        "scope IN ('account', 'ip')",
    )
    _replace_check(
        "core.auth_event",
        "auth_event_event_check",
        "event IN ('login_succeeded', 'login_failed', 'login_throttled', 'logout')",
    )
