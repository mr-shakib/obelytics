"""IQAC CQI register (improvement items through their lifecycle) and meetings

Revision ID: 0070_iqac_cqi_register
Revises: 0069_iqac_work_plan
Create Date: 2026-12-08 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0070_iqac_cqi_register"
down_revision: Union[str, None] = "0069_iqac_work_plan"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = postgresql.UUID(as_uuid=True)
_PERMISSION = "iqac.cqi.manage"
_DESCRIPTION = ("Run the IQAC's CQI register and meetings: raise, review and close "
                "improvement items")
_ROLES = ["Super Admin", "IQAC Director", "IQAC Officer"]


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
        "meetings",
        _id(), _org(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("meeting_type", sa.String(30), nullable=False),
        sa.Column("held_on", sa.Date(), nullable=False),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("agenda", sa.Text(), nullable=True),
        sa.Column("minutes", sa.Text(), nullable=True),
        sa.Column("attendee_user_ids", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        sa.Column("guests", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="SCHEDULED"),
        sa.Column("minutes_document_id", _UUID,
                  sa.ForeignKey("iqac.evidence_documents.id", ondelete="SET NULL"),
                  nullable=True),
        _user("finalized_by"),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        _user("created_by"),
        _ts(), _ts("updated_at"),
        sa.CheckConstraint("status IN ('SCHEDULED','FINALIZED')",
                           name="chk_iqac_meeting_status"),
        schema="iqac",
    )
    _index("meetings", "organization_id")

    op.create_table(
        "cqi_items",
        _id(), _org(),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("po_gap_id", _UUID,
                  sa.ForeignKey("cqi.po_attainment_gaps.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("meeting_id", _UUID, sa.ForeignKey("iqac.meetings.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("department_id", _UUID,
                  sa.ForeignKey("org.departments.id", ondelete="SET NULL"), nullable=True),
        _user("owner_user_id"),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("action_plan", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="IDENTIFIED"),
        sa.Column("cycle", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("implementation_note", sa.Text(), nullable=True),
        sa.Column("effectiveness", sa.String(20), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        _user("reviewed_by"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        _user("created_by"),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("organization_id", "number", name="uq_iqac_cqi_item_number"),
        sa.CheckConstraint(
            "status IN ('IDENTIFIED','PLANNED','IMPLEMENTED','CLOSED','DROPPED')",
            name="chk_iqac_cqi_status",
        ),
        sa.CheckConstraint(
            "source IN ('ATTAINMENT_GAP','MEETING','SURVEY','AUDIT','EXTERNAL_REVIEW','OTHER')",
            name="chk_iqac_cqi_source",
        ),
        sa.CheckConstraint(
            "effectiveness IS NULL OR effectiveness IN ('EFFECTIVE','NOT_EFFECTIVE')",
            name="chk_iqac_cqi_effectiveness",
        ),
        schema="iqac",
    )
    _index("cqi_items", "organization_id", "po_gap_id", "meeting_id", "department_id",
           "owner_user_id")

    op.create_table(
        "cqi_item_criteria",
        _id(), _org(),
        sa.Column("item_id", _UUID, sa.ForeignKey("iqac.cqi_items.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("criterion_id", _UUID, sa.ForeignKey("iqac.criteria.id", ondelete="CASCADE"),
                  nullable=False),
        sa.UniqueConstraint("item_id", "criterion_id", name="uq_iqac_cqi_item_criterion"),
        schema="iqac",
    )
    _index("cqi_item_criteria", "organization_id", "item_id", "criterion_id")

    op.create_table(
        "cqi_item_evidence",
        _id(), _org(),
        sa.Column("item_id", _UUID, sa.ForeignKey("iqac.cqi_items.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("document_id", _UUID,
                  sa.ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"),
                  nullable=False),
        _user("attached_by"),
        _ts(),
        sa.UniqueConstraint("item_id", "document_id", name="uq_iqac_cqi_item_evidence"),
        schema="iqac",
    )
    _index("cqi_item_evidence", "organization_id", "item_id", "document_id")

    op.execute(
        sa.text(
            """
            INSERT INTO iam.permissions (code, description, tier, module)
            VALUES (:code, :description, 'SYSTEM', 'iqac')
            ON CONFLICT (code) DO NOTHING
            """
        ).bindparams(code=_PERMISSION, description=_DESCRIPTION)
    )
    op.execute(
        sa.text(
            """
            INSERT INTO iam.role_permissions (role_id, permission_id)
            SELECT r.id, p.id
            FROM iam.roles r JOIN iam.permissions p ON p.code = :code
            WHERE r.name = ANY(:roles)
            ON CONFLICT DO NOTHING
            """
        ).bindparams(code=_PERMISSION, roles=_ROLES)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DELETE FROM iam.role_permissions rp
            USING iam.permissions p
            WHERE rp.permission_id = p.id AND p.code = :code
            """
        ).bindparams(code=_PERMISSION)
    )
    op.execute(sa.text("DELETE FROM iam.permissions WHERE code = :code").bindparams(
        code=_PERMISSION))
    for table in ("cqi_item_evidence", "cqi_item_criteria", "cqi_items", "meetings"):
        op.drop_table(table, schema="iqac")
