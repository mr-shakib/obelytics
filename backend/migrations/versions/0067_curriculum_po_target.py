"""Curricula set the PO attainment target (was a fixed 50%)

Revision ID: 0067_curriculum_po_target
Revises: 0066_fydp_co_marks
Create Date: 2026-12-08 00:00:00.000000

A program outcome is attained in a section when more than `po_target_pct` % of its
students reach the curriculum's CO threshold; CQI flags a PO gap when the program's
mean for a term is at or below it. Every existing curriculum gets 50, the value that
was hardcoded, so no result changes until a coordinator sets another target.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0067_curriculum_po_target"
down_revision: Union[str, None] = "0066_fydp_co_marks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "curricula",
        sa.Column("po_target_pct", sa.Numeric(5, 2), nullable=False, server_default=sa.text("50.00")),
        schema="curriculum",
    )


def downgrade() -> None:
    op.drop_column("curricula", "po_target_pct", schema="curriculum")
