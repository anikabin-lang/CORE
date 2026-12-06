"""Allow ``uncertain`` as a first-class human review decision (UX Workbench).

Revision ID: 0011
Revises: 0009
Create Date: 2026-12-06

Extends ``core.human_review`` (``human_review_decision_check`` and
``human_review_plain_decisions``) so reviewers can mark a prediction uncertain
without altering the prediction or the append-only ``human_review`` table.
Existing FORCE RLS policies and ``core_app`` grants are unchanged.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _replace_check(name: str, condition: str) -> None:
    op.execute(f"ALTER TABLE core.human_review DROP CONSTRAINT {name}")
    op.execute(f"ALTER TABLE core.human_review ADD CONSTRAINT {name} CHECK ({condition})")


def upgrade() -> None:
    _replace_check(
        "human_review_decision_check",
        "decision IN ('accepted', 'corrected', 'uncertain', 'rejected', 'added')",
    )
    _replace_check(
        "human_review_plain_decisions",
        "decision NOT IN ('accepted', 'uncertain', 'rejected') "
        "OR (corrected_label_code IS NULL AND corrected_payload IS NULL)",
    )


def downgrade() -> None:
    # Fails intentionally if any 'uncertain' review rows exist: audit history is
    # append-only and never rewritten or deleted on downgrade.
    _replace_check(
        "human_review_plain_decisions",
        "decision NOT IN ('accepted', 'rejected') "
        "OR (corrected_label_code IS NULL AND corrected_payload IS NULL)",
    )
    _replace_check(
        "human_review_decision_check",
        "decision IN ('accepted', 'corrected', 'rejected', 'added')",
    )
