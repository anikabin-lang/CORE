"""Model runs and predictions come only from the model service (D-050).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-07

The inference adapter ``mock`` and the source ``mock`` no longer exist: a run
is made by the ``http`` adapter and every run and prediction has source
``live``. The checks that allowed ``mock`` are replaced. They are added
``NOT VALID`` so that rows an earlier development database may still hold are
left untouched (predictions are immutable); every new row is checked.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _execute_script(sql: str) -> None:
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    _execute_script("""
ALTER TABLE core.model_run
  DROP CONSTRAINT model_run_mock_source,
  DROP CONSTRAINT model_run_adapter_check,
  DROP CONSTRAINT model_run_source_check,
  ADD CONSTRAINT model_run_adapter_check CHECK (adapter = 'http') NOT VALID,
  ADD CONSTRAINT model_run_source_check CHECK (source = 'live') NOT VALID;
ALTER TABLE core.prediction
  DROP CONSTRAINT prediction_source_check,
  ADD CONSTRAINT prediction_source_check CHECK (source = 'live') NOT VALID;
""")


def downgrade() -> None:
    _execute_script("""
ALTER TABLE core.model_run
  DROP CONSTRAINT model_run_adapter_check,
  DROP CONSTRAINT model_run_source_check,
  ADD CONSTRAINT model_run_adapter_check CHECK (adapter IN ('mock', 'http')),
  ADD CONSTRAINT model_run_source_check CHECK (source IN ('mock', 'live')),
  ADD CONSTRAINT model_run_mock_source CHECK ((adapter = 'mock') = (source = 'mock'));
ALTER TABLE core.prediction
  DROP CONSTRAINT prediction_source_check,
  ADD CONSTRAINT prediction_source_check CHECK (source IN ('mock', 'live'));
""")
