"""IQAC work plan: annual plans, activities, their criteria and evidence

Revision ID: 0069_iqac_work_plan
Revises: 0068_iqac_evidence
Create Date: 2026-12-08 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0069_iqac_work_plan"
down_revision: Union[str, None] = "0068_iqac_evidence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = postgresql.UUID(as_uuid=True)

_PERMISSIONS = [
    ("iqac.plan.manage", "Write the IQAC work plan: plans, activities, owners and due dates"),
    ("iqac.plan.approve", "Approve and close the IQAC work plan"),
]
_GRANTS = {
    "Super Admin": ["iqac.plan.manage", "iqac.plan.approve"],
    "IQAC Director": ["iqac.plan.manage", "iqac.plan.approve"],
    "IQAC Officer": ["iqac.plan.manage"],
}


def _id():
    return sa.Column("id", _UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _org():
    return sa.Column(
        "organization_id", _UUID,
        sa.ForeignKey("org.organizations.id", ondelete="RESTRICT"), nullable=False,
    )


def _ts(name: str = "created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _user(name: str):
    return sa.Column(name, _UUID, sa.ForeignKey("iam.users.id", ondelete="SET NULL"),
                     nullable=True)


def _index(table: str, *columns: str) -> None:
    for column in columns:
        op.create_index(f"ix_iqac_{table}_{column}", table, [column], schema="iqac")


def upgrade() -> None:
    op.create_table(
        "work_plans",
        _id(), _org(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("academic_year", sa.String(20), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT"),
        _user("approved_by"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        _user("created_by"),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("organization_id", "academic_year", name="uq_iqac_plan_org_year"),
        sa.CheckConstraint("status IN ('DRAFT','APPROVED','CLOSED')",
                           name="chk_iqac_plan_status"),
        schema="iqac",
    )
    _index("work_plans", "organization_id")

    op.create_table(
        "activities",
        _id(), _org(),
        sa.Column("plan_id", _UUID, sa.ForeignKey("iqac.work_plans.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("department_id", _UUID,
                  sa.ForeignKey("org.departments.id", ondelete="SET NULL"), nullable=True),
        _user("owner_user_id"),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PLANNED"),
        sa.Column("progress_note", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        _user("created_by"),
        _ts(), _ts("updated_at"),
        sa.CheckConstraint("status IN ('PLANNED','IN_PROGRESS','DONE','CANCELLED')",
                           name="chk_iqac_activity_status"),
        sa.CheckConstraint("start_date IS NULL OR start_date <= due_date",
                           name="chk_iqac_activity_dates"),
        schema="iqac",
    )
    _index("activities", "organization_id", "plan_id", "department_id", "owner_user_id")

    op.create_table(
        "activity_criteria",
        _id(), _org(),
        sa.Column("activity_id", _UUID, sa.ForeignKey("iqac.activities.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("criterion_id", _UUID, sa.ForeignKey("iqac.criteria.id", ondelete="CASCADE"),
                  nullable=False),
        sa.UniqueConstraint("activity_id", "criterion_id", name="uq_iqac_activity_criterion"),
        schema="iqac",
    )
    _index("activity_criteria", "organization_id", "activity_id", "criterion_id")

    op.create_table(
        "activity_evidence",
        _id(), _org(),
        sa.Column("activity_id", _UUID, sa.ForeignKey("iqac.activities.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("document_id", _UUID,
                  sa.ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"),
                  nullable=False),
        _user("attached_by"),
        _ts(),
        sa.UniqueConstraint("activity_id", "document_id", name="uq_iqac_activity_evidence"),
        schema="iqac",
    )
    _index("activity_evidence", "organization_id", "activity_id", "document_id")

    for code, description in _PERMISSIONS:
        op.execute(
            sa.text(
                """
                INSERT INTO iam.permissions (code, description, tier, module)
                VALUES (:code, :description, 'SYSTEM', 'iqac')
                ON CONFLICT (code) DO NOTHING
                """
            ).bindparams(code=code, description=description)
        )
    for role, codes in _GRANTS.items():
        op.execute(
            sa.text(
                """
                INSERT INTO iam.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM iam.roles r JOIN iam.permissions p ON p.code = ANY(:codes)
                WHERE r.name = :role
                ON CONFLICT DO NOTHING
                """
            ).bindparams(role=role, codes=codes)
        )


def downgrade() -> None:
    codes = [c for c, _ in _PERMISSIONS]
    op.execute(
        sa.text(
            """
            DELETE FROM iam.role_permissions rp
            USING iam.permissions p
            WHERE rp.permission_id = p.id AND p.code = ANY(:codes)
            """
        ).bindparams(codes=codes)
    )
    op.execute(sa.text("DELETE FROM iam.permissions WHERE code = ANY(:codes)").bindparams(
        codes=codes))
    for table in ("activity_evidence", "activity_criteria", "activities", "work_plans"):
        op.drop_table(table, schema="iqac")
