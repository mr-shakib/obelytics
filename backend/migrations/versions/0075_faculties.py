"""Faculties group departments; programs say whether they are engineering programs

Revision ID: 0075_faculties
Revises: 0074_integrity_leaders_only
Create Date: 2026-12-09 00:00:00.000000

The IQAC works faculty by faculty: each faculty's departments, and in each department
its BAETE criteria (engineering programs only) and its BAC standards. A department may
have no faculty yet. Programs whose title mentions engineering start out flagged as
engineering programs; coordinators can change the flag.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0075_faculties"
down_revision: Union[str, None] = "0074_integrity_leaders_only"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "faculties",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", UUID(as_uuid=True),
                  sa.ForeignKey("org.organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("short_name", sa.String(30), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("order_index", sa.SmallInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        schema="org",
    )
    op.create_index("ix_org_faculties_organization_id", "faculties", ["organization_id"],
                    schema="org")
    op.create_index(
        "uq_org_faculty_short_name_active", "faculties", ["organization_id", "short_name"],
        unique=True, schema="org", postgresql_where=sa.text("status = 'ACTIVE'"),
    )

    op.add_column("departments", sa.Column("faculty_id", UUID(as_uuid=True), nullable=True),
                  schema="org")
    op.create_foreign_key(
        "fk_org_departments_faculty_id", "departments", "faculties", ["faculty_id"], ["id"],
        source_schema="org", referent_schema="org", ondelete="RESTRICT",
    )
    op.create_index("ix_org_departments_faculty_id", "departments", ["faculty_id"], schema="org")

    op.add_column(
        "programs",
        sa.Column("is_engineering", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        schema="org",
    )
    op.execute("UPDATE org.programs SET is_engineering = true WHERE title ILIKE '%engineering%'")


def downgrade() -> None:
    op.drop_column("programs", "is_engineering", schema="org")
    op.drop_index("ix_org_departments_faculty_id", table_name="departments", schema="org")
    op.drop_constraint("fk_org_departments_faculty_id", "departments", schema="org",
                       type_="foreignkey")
    op.drop_column("departments", "faculty_id", schema="org")
    op.drop_index("uq_org_faculty_short_name_active", table_name="faculties", schema="org")
    op.drop_index("ix_org_faculties_organization_id", table_name="faculties", schema="org")
    op.drop_table("faculties", schema="org")
