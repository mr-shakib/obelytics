"""IQAC stakeholder surveys answered anonymously through a public link

Revision ID: 0072_iqac_surveys
Revises: 0071_iqac_attainment_check
Create Date: 2026-12-08 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0072_iqac_surveys"
down_revision: Union[str, None] = "0071_iqac_attainment_check"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = postgresql.UUID(as_uuid=True)
_PERMISSION = "iqac.survey.manage"
_DESCRIPTION = ("Run stakeholder surveys: write them, open them to respondents, read and file "
                "the results")
_ROLES = ["Super Admin", "IQAC Director", "IQAC Officer"]


def _id():
    return sa.Column("id", _UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _org():
    return sa.Column("organization_id", _UUID,
                     sa.ForeignKey("org.organizations.id", ondelete="RESTRICT"), nullable=False)


def _ts(name: str = "created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "surveys",
        _id(), _org(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("audience", sa.String(20), nullable=False),
        sa.Column("academic_year", sa.String(20), nullable=False),
        sa.Column("department_id", _UUID,
                  sa.ForeignKey("org.departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT"),
        sa.Column("public_token", sa.String(40), nullable=False, unique=True),
        sa.Column("closes_on", sa.Date(), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("results_document_id", _UUID,
                  sa.ForeignKey("iqac.evidence_documents.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("iam.users.id", ondelete="SET NULL"),
                  nullable=True),
        _ts(), _ts("updated_at"),
        sa.CheckConstraint("status IN ('DRAFT','OPEN','CLOSED')", name="chk_iqac_survey_status"),
        sa.CheckConstraint(
            "audience IN ('STUDENT','ALUMNI','EMPLOYER','FACULTY','PARENT','OTHER')",
            name="chk_iqac_survey_audience",
        ),
        schema="iqac",
    )
    op.create_index("ix_iqac_surveys_organization_id", "surveys", ["organization_id"],
                    schema="iqac")
    op.create_index("ix_iqac_surveys_department_id", "surveys", ["department_id"], schema="iqac")

    op.create_table(
        "survey_questions",
        _id(), _org(),
        sa.Column("survey_id", _UUID, sa.ForeignKey("iqac.surveys.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(500), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("options", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("kind IN ('RATING','CHOICE','TEXT')", name="chk_iqac_question_kind"),
        schema="iqac",
    )
    op.create_index("ix_iqac_survey_questions_organization_id", "survey_questions",
                    ["organization_id"], schema="iqac")
    op.create_index("ix_iqac_survey_questions_survey_id", "survey_questions", ["survey_id"],
                    schema="iqac")

    op.create_table(
        "survey_responses",
        _id(), _org(),
        sa.Column("survey_id", _UUID, sa.ForeignKey("iqac.surveys.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("client_token", sa.String(64), nullable=True),
        _ts("submitted_at"),
        sa.UniqueConstraint("survey_id", "client_token", name="uq_iqac_survey_response_client"),
        schema="iqac",
    )
    op.create_index("ix_iqac_survey_responses_organization_id", "survey_responses",
                    ["organization_id"], schema="iqac")
    op.create_index("ix_iqac_survey_responses_survey_id", "survey_responses", ["survey_id"],
                    schema="iqac")

    op.execute(sa.text(
        "INSERT INTO iam.permissions (code, description, tier, module) "
        "VALUES (:code, :description, 'SYSTEM', 'iqac') ON CONFLICT (code) DO NOTHING"
    ).bindparams(code=_PERMISSION, description=_DESCRIPTION))
    op.execute(sa.text(
        "INSERT INTO iam.role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM iam.roles r JOIN iam.permissions p ON p.code = :code "
        "WHERE r.name = ANY(:roles) ON CONFLICT DO NOTHING"
    ).bindparams(code=_PERMISSION, roles=_ROLES))


def downgrade() -> None:
    op.execute(sa.text(
        "DELETE FROM iam.role_permissions rp USING iam.permissions p "
        "WHERE rp.permission_id = p.id AND p.code = :code"
    ).bindparams(code=_PERMISSION))
    op.execute(sa.text("DELETE FROM iam.permissions WHERE code = :code").bindparams(
        code=_PERMISSION))
    for table in ("survey_responses", "survey_questions", "surveys"):
        op.drop_table(table, schema="iqac")
