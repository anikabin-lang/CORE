"""A region prediction may carry no confidence (D-046).

The first real model's softmax values are uncalibrated, so it reports none, and
the application must not invent one. Instances still require a confidence.
Existing rows are not touched.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _constraint(condition: str) -> None:
    op.execute(
        "ALTER TABLE core.prediction DROP CONSTRAINT prediction_confidence_unless_composition"
    )
    op.execute(
        "ALTER TABLE core.prediction ADD CONSTRAINT prediction_confidence_unless_composition "
        f"CHECK ({condition})"
    )


def upgrade() -> None:
    _constraint("type <> 'instance' OR confidence IS NOT NULL")


def downgrade() -> None:
    # Fails, on purpose, if uncalibrated predictions exist: they are not rewritten.
    _constraint("type = 'composition' OR confidence IS NOT NULL")
