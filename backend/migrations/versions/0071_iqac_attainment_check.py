"""IQAC register items: automatic effectiveness check against later PO attainment

Revision ID: 0071_iqac_attainment_check
Revises: 0070_iqac_cqi_register
Create Date: 2026-12-08 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0071_iqac_attainment_check"
down_revision: Union[str, None] = "0070_iqac_cqi_register"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cqi_items", sa.Column(
        "check_term_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("curriculum.academic_terms.id", ondelete="SET NULL"), nullable=True,
    ), schema="iqac")
    op.add_column("cqi_items", sa.Column("check_attainment_pct", sa.Numeric(5, 2), nullable=True),
                  schema="iqac")
    op.add_column("cqi_items", sa.Column("check_target_pct", sa.Numeric(5, 2), nullable=True),
                  schema="iqac")
    op.add_column("cqi_items", sa.Column("check_verdict", sa.String(20), nullable=True),
                  schema="iqac")
    op.add_column("cqi_items", sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
                  schema="iqac")
    op.create_check_constraint(
        "chk_iqac_cqi_check_verdict", "cqi_items",
        "check_verdict IS NULL OR check_verdict IN ('MET','IMPROVED','NOT_IMPROVED')",
        schema="iqac",
    )


def downgrade() -> None:
    op.drop_constraint("chk_iqac_cqi_check_verdict", "cqi_items", schema="iqac")
    for column in ("checked_at", "check_verdict", "check_target_pct", "check_attainment_pct",
                   "check_term_id"):
        op.drop_column("cqi_items", column, schema="iqac")
