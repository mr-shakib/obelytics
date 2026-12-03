"""FYDP — Final Year Design Project: policy, groups, attempts, boards, marks, deliverables

Revision ID: 0065_fydp
Revises: 0064_live_docs
Create Date: 2026-12-02 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0065_fydp"
down_revision: Union[str, None] = "0064_live_docs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_JSONB = sa.dialects.postgresql.JSONB()
_NOW = sa.text("now()")
_PHASES = "('TITLE_DEFENSE', 'PHASE_I', 'PHASE_II')"
_CHECKPOINTS = "('PROPOSAL', 'TITLE_DEFENSE', 'PHASE_I', 'PRE_DEFENSE', 'FINAL_DEFENSE')"

_PERMISSIONS = [
    ("fydp.read", "View all FYDP groups, boards and progress in your programs"),
    ("fydp.manage", "Run the FYDP: groups, supervisors, boards, phase decisions, result compilation"),
    ("fydp.evaluate", "Supervise or examine the FYDP groups you are assigned to"),
    ("student.fydp.own", "View own FYDP group and submit deliverable links"),
]
_GRANTS = {
    "Super Admin": ["fydp.read", "fydp.manage", "fydp.evaluate", "student.fydp.own"],
    "Program Coordinator": ["fydp.read", "fydp.manage", "fydp.evaluate", "student.fydp.own"],
    "Module Leader": ["fydp.evaluate"],
    "Section Teacher": ["fydp.evaluate"],
    "Student": ["student.fydp.own"],
}
_NEW_ROLES = {
    "FYDP Committee": (
        "Runs the Final Year Design Project: groups, boards, decisions, results",
        [
            "program.read", "curriculum.read", "po.read", "co.read", "mapping.co_po.read",
            "assessment.read", "attainment.read",
            "fydp.read", "fydp.manage", "fydp.evaluate",
            "notification.read.own",
        ],
    ),
    "External Examiner": (
        "Examines the FYDP final defenses they are assigned to",
        ["fydp.evaluate", "notification.read.own"],
    ),
}


def _id():
    return sa.Column("id", _UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _org():
    return sa.Column("organization_id", _UUID,
                     sa.ForeignKey("org.organizations.id", ondelete="RESTRICT"), nullable=False)


def _ts(name: str = "created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=_NOW)


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS fydp")

    op.create_table(
        "policies",
        _id(), _org(),
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("rules", _JSONB, nullable=False),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("organization_id", "version", name="uq_fydp_policy_org_version"),
        schema="fydp",
    )
    op.create_index("ix_fydp_policies_organization_id", "policies", ["organization_id"],
                    schema="fydp")
    op.create_index("uq_fydp_policy_active", "policies", ["organization_id"], unique=True,
                    postgresql_where=sa.text("is_active"), schema="fydp")

    op.create_table(
        "groups",
        _id(), _org(),
        sa.Column("program_id", _UUID, sa.ForeignKey("org.programs.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("batch_id", _UUID, sa.ForeignKey("curriculum.batches.id", ondelete="RESTRICT"),
                  nullable=True),
        sa.Column("policy_id", _UUID, sa.ForeignKey("fydp.policies.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("problem_statement", sa.Text(), nullable=True),
        sa.Column("supervisor_user_id", _UUID, nullable=True),
        sa.Column("co_supervisor_user_id", _UUID, nullable=True),
        sa.Column("stage", sa.String(20), nullable=False, server_default="PROPOSAL"),
        sa.Column("created_by_user_id", _UUID, nullable=True),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("organization_id", "code", name="uq_fydp_group_org_code"),
        sa.CheckConstraint(
            "stage IN ('PROPOSAL', 'TITLE_DEFENSE', 'PHASE_I', 'PRE_DEFENSE', 'FINAL_DEFENSE', "
            "'COMPLETED', 'WITHDRAWN')",
            name="ck_fydp_group_stage",
        ),
        schema="fydp",
    )
    for col in ("organization_id", "program_id", "supervisor_user_id", "co_supervisor_user_id"):
        op.create_index(f"ix_fydp_groups_{col}", "groups", [col], schema="fydp")

    op.create_table(
        "group_members",
        _id(), _org(),
        sa.Column("group_id", _UUID, sa.ForeignKey("fydp.groups.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("student_id", _UUID,
                  sa.ForeignKey("assessment.students.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        _ts("joined_at"),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("group_id", "student_id", name="uq_fydp_group_member"),
        sa.CheckConstraint("status IN ('ACTIVE', 'WITHDRAWN')", name="ck_fydp_member_status"),
        schema="fydp",
    )
    op.create_index("ix_fydp_group_members_organization_id", "group_members",
                    ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_group_members_group_id", "group_members", ["group_id"],
                    schema="fydp")
    op.create_index("uq_fydp_member_active_student", "group_members", ["student_id"],
                    unique=True, postgresql_where=sa.text("status = 'ACTIVE'"), schema="fydp")

    op.create_table(
        "boards",
        _id(), _org(),
        sa.Column("program_id", _UUID, sa.ForeignKey("org.programs.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("academic_term_id", _UUID,
                  sa.ForeignKey("curriculum.academic_terms.id", ondelete="RESTRICT"),
                  nullable=True),
        sa.Column("checkpoint", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("venue", sa.String(200), nullable=True),
        sa.Column("created_by_user_id", _UUID, nullable=True),
        _ts(), _ts("updated_at"),
        sa.CheckConstraint(
            "checkpoint IN ('TITLE_DEFENSE', 'PHASE_I', 'PRE_DEFENSE', 'FINAL_DEFENSE')",
            name="ck_fydp_board_checkpoint",
        ),
        schema="fydp",
    )
    op.create_index("ix_fydp_boards_organization_id", "boards", ["organization_id"],
                    schema="fydp")
    op.create_index("ix_fydp_boards_program_id", "boards", ["program_id"], schema="fydp")

    op.create_table(
        "board_members",
        _id(),
        sa.Column("board_id", _UUID, sa.ForeignKey("fydp.boards.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", _UUID, nullable=False),
        sa.Column("member_role", sa.String(20), nullable=False),
        _ts(),
        sa.UniqueConstraint("board_id", "user_id", name="uq_fydp_board_member"),
        sa.CheckConstraint(
            "member_role IN ('CHAIR', 'INTERNAL_EVALUATOR', 'EXTERNAL_EXAMINER')",
            name="ck_fydp_board_member_role",
        ),
        schema="fydp",
    )
    op.create_index("ix_fydp_board_members_board_id", "board_members", ["board_id"],
                    schema="fydp")
    op.create_index("ix_fydp_board_members_user_id", "board_members", ["user_id"],
                    schema="fydp")

    op.create_table(
        "attempts",
        _id(), _org(),
        sa.Column("group_id", _UUID, sa.ForeignKey("fydp.groups.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("checkpoint", sa.String(20), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("academic_term_id", _UUID,
                  sa.ForeignKey("curriculum.academic_terms.id", ondelete="RESTRICT"),
                  nullable=True),
        sa.Column("section_offering_id", _UUID,
                  sa.ForeignKey("curriculum.section_offerings.id", ondelete="RESTRICT"),
                  nullable=True),
        sa.Column("board_id", _UUID, sa.ForeignKey("fydp.boards.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("outcome", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("supervisor_recommended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supervisor_recommended_by_user_id", _UUID, nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_by_user_id", _UUID, nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("group_id", "checkpoint", "attempt_no", name="uq_fydp_attempt_no"),
        sa.CheckConstraint(f"checkpoint IN {_CHECKPOINTS}", name="ck_fydp_attempt_checkpoint"),
        sa.CheckConstraint(
            "outcome IN ('OPEN', 'APPROVED', 'REVISION', 'MAKE_UP', 'NEXT_TERM', 'CANCELLED')",
            name="ck_fydp_attempt_outcome",
        ),
        schema="fydp",
    )
    for col in ("organization_id", "group_id", "section_offering_id", "board_id"):
        op.create_index(f"ix_fydp_attempts_{col}", "attempts", [col], schema="fydp")
    op.create_index("uq_fydp_attempt_one_open", "attempts", ["group_id"], unique=True,
                    postgresql_where=sa.text("outcome = 'OPEN'"), schema="fydp")

    op.create_table(
        "marks",
        _id(), _org(),
        sa.Column("attempt_id", _UUID, sa.ForeignKey("fydp.attempts.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("student_id", _UUID,
                  sa.ForeignKey("assessment.students.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("evaluator_role", sa.String(20), nullable=False),
        sa.Column("co_code", sa.String(20), nullable=False),
        sa.Column("marks", sa.Numeric(6, 2), nullable=False),
        sa.Column("entered_by_user_id", _UUID, nullable=True),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("attempt_id", "student_id", "evaluator_role", "co_code",
                            name="uq_fydp_mark"),
        sa.CheckConstraint("evaluator_role IN ('SUPERVISOR', 'EXAMINER')",
                           name="ck_fydp_mark_role"),
        sa.CheckConstraint("marks >= 0", name="ck_fydp_mark_non_negative"),
        schema="fydp",
    )
    op.create_index("ix_fydp_marks_organization_id", "marks", ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_marks_attempt_id", "marks", ["attempt_id"], schema="fydp")

    op.create_table(
        "deliverables",
        _id(), _org(),
        sa.Column("group_id", _UUID, sa.ForeignKey("fydp.groups.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("phase", sa.String(20), nullable=False),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("url", sa.String(1000), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="SUBMITTED"),
        sa.Column("submitted_by_user_id", _UUID, nullable=True),
        _ts("submitted_at"),
        sa.Column("reviewed_by_user_id", _UUID, nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.Text(), nullable=True),
        _ts("updated_at"),
        sa.UniqueConstraint("group_id", "phase", "code", name="uq_fydp_deliverable"),
        sa.CheckConstraint(f"phase IN {_PHASES}", name="ck_fydp_deliverable_phase"),
        sa.CheckConstraint("status IN ('SUBMITTED', 'ACCEPTED', 'RETURNED')",
                           name="ck_fydp_deliverable_status"),
        schema="fydp",
    )
    op.create_index("ix_fydp_deliverables_organization_id", "deliverables",
                    ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_deliverables_group_id", "deliverables", ["group_id"],
                    schema="fydp")

    op.create_table(
        "supervision_meetings",
        _id(), _org(),
        sa.Column("group_id", _UUID, sa.ForeignKey("fydp.groups.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("phase", sa.String(20), nullable=False),
        sa.Column("met_on", sa.Date(), nullable=False),
        sa.Column("checklist", _JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recorded_by_user_id", _UUID, nullable=True),
        _ts(),
        sa.CheckConstraint(f"phase IN {_PHASES}", name="ck_fydp_meeting_phase"),
        schema="fydp",
    )
    op.create_index("ix_fydp_supervision_meetings_organization_id", "supervision_meetings",
                    ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_supervision_meetings_group_id", "supervision_meetings",
                    ["group_id"], schema="fydp")

    op.create_table(
        "readiness_checks",
        _id(), _org(),
        sa.Column("attempt_id", _UUID, sa.ForeignKey("fydp.attempts.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("checklist", _JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("plagiarism_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("ai_content_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("report_url", sa.String(1000), nullable=True),
        sa.Column("checked_by_user_id", _UUID, nullable=True),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("attempt_id", name="uq_fydp_readiness_attempt"),
        schema="fydp",
    )
    op.create_index("ix_fydp_readiness_checks_organization_id", "readiness_checks",
                    ["organization_id"], schema="fydp")

    op.create_table(
        "research_outputs",
        _id(), _org(),
        sa.Column("group_id", _UUID, sa.ForeignKey("fydp.groups.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("venue", sa.String(300), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="PLANNED"),
        sa.Column("url", sa.String(1000), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("created_by_user_id", _UUID, nullable=True),
        _ts(), _ts("updated_at"),
        sa.CheckConstraint("kind IN ('JOURNAL', 'CONFERENCE', 'OTHER')",
                           name="ck_fydp_research_kind"),
        sa.CheckConstraint(
            "status IN ('PLANNED', 'SUBMITTED', 'ACCEPTED', 'PUBLISHED', 'REJECTED')",
            name="ck_fydp_research_status",
        ),
        schema="fydp",
    )
    op.create_index("ix_fydp_research_outputs_organization_id", "research_outputs",
                    ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_research_outputs_group_id", "research_outputs", ["group_id"],
                    schema="fydp")

    op.create_table(
        "compiled_assessments",
        _id(), _org(),
        sa.Column("section_offering_id", _UUID,
                  sa.ForeignKey("curriculum.section_offerings.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("co_code", sa.String(20), nullable=False),
        sa.Column("assessment_id", _UUID,
                  sa.ForeignKey("assessment.assessments.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("compiled_by_user_id", _UUID, nullable=True),
        _ts(),
        sa.UniqueConstraint("section_offering_id", "co_code",
                            name="uq_fydp_compiled_offering_co"),
        schema="fydp",
    )
    op.create_index("ix_fydp_compiled_assessments_organization_id", "compiled_assessments",
                    ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_compiled_assessments_section_offering_id",
                    "compiled_assessments", ["section_offering_id"], schema="fydp")

    op.create_table(
        "compiled_marksheet_questions",
        _id(), _org(),
        sa.Column("section_offering_id", _UUID,
                  sa.ForeignKey("curriculum.section_offerings.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("question_id", _UUID,
                  sa.ForeignKey("assessment.marksheet_questions.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        _ts(),
        schema="fydp",
    )
    op.create_index("ix_fydp_compiled_marksheet_questions_organization_id",
                    "compiled_marksheet_questions", ["organization_id"], schema="fydp")
    op.create_index("ix_fydp_compiled_marksheet_questions_section_offering_id",
                    "compiled_marksheet_questions", ["section_offering_id"], schema="fydp")

    # ── Permissions and roles ─────────────────────────────────────────────────
    for code, description in _PERMISSIONS:
        op.execute(
            sa.text(
                """
                INSERT INTO iam.permissions (code, description, tier, module)
                VALUES (:code, :description, 'SYSTEM', 'fydp')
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
    # The two new roles, in every organization that already has the standard roles.
    for role, (description, codes) in _NEW_ROLES.items():
        op.execute(
            sa.text(
                """
                INSERT INTO iam.roles (organization_id, name, description, is_system_role)
                SELECT DISTINCT r.organization_id, :role, :description, true
                FROM iam.roles r
                WHERE r.name = 'Super Admin'
                ON CONFLICT (organization_id, name) DO NOTHING
                """
            ).bindparams(role=role, description=description)
        )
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
    names = list(_NEW_ROLES)
    op.execute(
        sa.text(
            """
            DELETE FROM iam.user_role_assignments a
            USING iam.roles r
            WHERE a.role_id = r.id AND r.name = ANY(:names)
            """
        ).bindparams(names=names)
    )
    op.execute(sa.text("DELETE FROM iam.roles WHERE name = ANY(:names)").bindparams(names=names))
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
    for table in (
        "compiled_marksheet_questions", "compiled_assessments", "research_outputs", "readiness_checks", "supervision_meetings",
        "deliverables", "marks", "attempts", "board_members", "boards", "group_members",
        "groups", "policies",
    ):
        op.drop_table(table, schema="fydp")
    op.execute("DROP SCHEMA IF EXISTS fydp")
