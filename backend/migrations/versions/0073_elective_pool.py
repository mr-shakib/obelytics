"""Electives as a pool: a semester has elective slots, electives need no semester

Revision ID: 0073_elective_pool
Revises: 0072_iqac_surveys
Create Date: 2026-12-08 00:00:00.000000

A curriculum lists its electives once, in a pool, and each semester says how many
electives students take in it ("Elective I", "Elective II"). An elective slot without a
semester belongs to the pool; core courses still need a semester. Electives already
placed in a semester stay there until someone moves them to the pool.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0073_elective_pool"
down_revision: Union[str, None] = "0072_iqac_surveys"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "curriculum_term_definitions",
        sa.Column("elective_slots", sa.SmallInteger(), nullable=False, server_default="0"),
        schema="curriculum",
    )
    op.create_check_constraint(
        "ck_curriculum_term_def_elective_slots",
        "curriculum_term_definitions",
        "elective_slots >= 0",
        schema="curriculum",
    )
    op.alter_column(
        "curriculum_course_slots",
        "curriculum_term_definition_id",
        nullable=True,
        schema="curriculum",
    )
    op.create_check_constraint(
        "ck_curriculum_course_slot_core_has_term",
        "curriculum_course_slots",
        "is_elective OR curriculum_term_definition_id IS NOT NULL",
        schema="curriculum",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_curriculum_course_slot_core_has_term", "curriculum_course_slots", schema="curriculum"
    )
    # Pool electives have no semester: they cannot survive the downgrade.
    op.execute(
        "DELETE FROM curriculum.curriculum_course_slots WHERE curriculum_term_definition_id IS NULL"
    )
    op.alter_column(
        "curriculum_course_slots",
        "curriculum_term_definition_id",
        nullable=False,
        schema="curriculum",
    )
    op.drop_constraint(
        "ck_curriculum_term_def_elective_slots", "curriculum_term_definitions", schema="curriculum"
    )
    op.drop_column("curriculum_term_definitions", "elective_slots", schema="curriculum")
