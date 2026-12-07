"""Indexes for the dashboard summary and the status filters (D-053).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-07

Every per-organisation count and status filter the dashboard and the list pages use
starts with ``organization_id``, then the column it groups or filters on. The weekly
load figures read ``received_at`` within one organisation.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _execute_script(sql: str) -> None:
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    _execute_script("""
CREATE INDEX incoming_load_status_idx ON core.incoming_load (organization_id, status);
CREATE INDEX incoming_load_origin_kind_idx ON core.incoming_load (organization_id, origin_kind);
CREATE INDEX incoming_load_received_idx ON core.incoming_load (organization_id, received_at);
CREATE INDEX inspection_status_idx ON core.inspection (organization_id, status);
CREATE INDEX project_status_idx ON core.project (organization_id, status);
""")


def downgrade() -> None:
    _execute_script("""
DROP INDEX core.project_status_idx;
DROP INDEX core.inspection_status_idx;
DROP INDEX core.incoming_load_received_idx;
DROP INDEX core.incoming_load_origin_kind_idx;
DROP INDEX core.incoming_load_status_idx;
""")
