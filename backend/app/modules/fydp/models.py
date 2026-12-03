"""
FYDP (Final Year Design Project) records.

A group of students works through the checkpoints of the guidebook — proposal,
Title Defense, Phase-I, Pre-Defense, Final Defense — across three terms. Each try
at a checkpoint is an attempt; a failed attempt opens the next one (revision,
make-up or next term, as the policy says). Marks are given per student, per
evaluator (supervisor or examiner) and per CO, against the attempt where the
phase is examined.
"""

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID

from app.core.database import Base

_NOW = sa.text("now()")
_PHASES = "('TITLE_DEFENSE', 'PHASE_I', 'PHASE_II')"
_CHECKPOINTS = "('PROPOSAL', 'TITLE_DEFENSE', 'PHASE_I', 'PRE_DEFENSE', 'FINAL_DEFENSE')"


def _id():
    return Column(PGUUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _org():
    return Column(
        PGUUID(as_uuid=True),
        ForeignKey("org.organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


def _created():
    return Column(DateTime(timezone=True), nullable=False, server_default=_NOW)


def _updated():
    return Column(DateTime(timezone=True), nullable=False, server_default=_NOW, onupdate=_NOW)


class FYDPPolicy(Base):
    """One issue of the FYDP guidebook, as rules (see app/modules/fydp/guidebook.py)."""

    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "version", name="uq_fydp_policy_org_version"),
        Index(
            "uq_fydp_policy_active", "organization_id", unique=True,
            postgresql_where=sa.text("is_active"),
        ),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    version = Column(String(20), nullable=False)
    title = Column(String(255), nullable=False)
    effective_date = Column(Date, nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=sa.text("true"))
    rules = Column(JSONB, nullable=False)
    created_at = _created()
    updated_at = _updated()


class FYDPGroup(Base):
    __tablename__ = "groups"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_fydp_group_org_code"),
        CheckConstraint(
            f"stage IN {_CHECKPOINTS[:-1]}, 'COMPLETED', 'WITHDRAWN')",
            name="ck_fydp_group_stage",
        ),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    program_id = Column(
        PGUUID(as_uuid=True), ForeignKey("org.programs.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    batch_id = Column(
        PGUUID(as_uuid=True), ForeignKey("curriculum.batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    policy_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.policies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code = Column(String(30), nullable=False)
    title = Column(String(300), nullable=False)
    problem_statement = Column(Text, nullable=True)
    # Plain UUIDs — no FK constraint (cross-schema IAM), as elsewhere
    supervisor_user_id = Column(PGUUID(as_uuid=True), nullable=True, index=True)
    co_supervisor_user_id = Column(PGUUID(as_uuid=True), nullable=True, index=True)
    stage = Column(String(20), nullable=False, server_default="PROPOSAL")
    created_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class FYDPGroupMember(Base):
    __tablename__ = "group_members"
    __table_args__ = (
        UniqueConstraint("group_id", "student_id", name="uq_fydp_group_member"),
        # A student is in at most one active group.
        Index(
            "uq_fydp_member_active_student", "student_id", unique=True,
            postgresql_where=sa.text("status = 'ACTIVE'"),
        ),
        CheckConstraint("status IN ('ACTIVE', 'WITHDRAWN')", name="ck_fydp_member_status"),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    group_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.groups.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    student_id = Column(
        PGUUID(as_uuid=True), ForeignKey("assessment.students.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status = Column(String(20), nullable=False, server_default="ACTIVE")
    joined_at = _created()
    left_at = Column(DateTime(timezone=True), nullable=True)


class FYDPBoard(Base):
    """An evaluation board: internal board, Pre-Defense board, or Final Defense board."""

    __tablename__ = "boards"
    __table_args__ = (
        CheckConstraint(
            "checkpoint IN ('TITLE_DEFENSE', 'PHASE_I', 'PRE_DEFENSE', 'FINAL_DEFENSE')",
            name="ck_fydp_board_checkpoint",
        ),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    program_id = Column(
        PGUUID(as_uuid=True), ForeignKey("org.programs.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    academic_term_id = Column(
        PGUUID(as_uuid=True), ForeignKey("curriculum.academic_terms.id", ondelete="RESTRICT"),
        nullable=True,
    )
    checkpoint = Column(String(20), nullable=False)
    name = Column(String(200), nullable=False)
    scheduled_at = Column(DateTime(timezone=True), nullable=True)
    venue = Column(String(200), nullable=True)
    created_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class FYDPBoardMember(Base):
    __tablename__ = "board_members"
    __table_args__ = (
        UniqueConstraint("board_id", "user_id", name="uq_fydp_board_member"),
        CheckConstraint(
            "member_role IN ('CHAIR', 'INTERNAL_EVALUATOR', 'EXTERNAL_EXAMINER')",
            name="ck_fydp_board_member_role",
        ),
        {"schema": "fydp"},
    )

    id = _id()
    board_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.boards.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id = Column(PGUUID(as_uuid=True), nullable=False, index=True)
    member_role = Column(String(20), nullable=False)
    created_at = _created()


class FYDPAttempt(Base):
    """One try at a checkpoint. Outcome OPEN until the board (or committee) decides."""

    __tablename__ = "attempts"
    __table_args__ = (
        UniqueConstraint("group_id", "checkpoint", "attempt_no", name="uq_fydp_attempt_no"),
        Index(
            "uq_fydp_attempt_one_open", "group_id", unique=True,
            postgresql_where=sa.text("outcome = 'OPEN'"),
        ),
        CheckConstraint(f"checkpoint IN {_CHECKPOINTS}", name="ck_fydp_attempt_checkpoint"),
        CheckConstraint(
            "outcome IN ('OPEN', 'APPROVED', 'REVISION', 'MAKE_UP', 'NEXT_TERM', 'CANCELLED')",
            name="ck_fydp_attempt_outcome",
        ),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    group_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.groups.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    checkpoint = Column(String(20), nullable=False)
    attempt_no = Column(Integer, nullable=False, server_default="1")
    academic_term_id = Column(
        PGUUID(as_uuid=True), ForeignKey("curriculum.academic_terms.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # The FYDP course offering this phase's marks are compiled into.
    section_offering_id = Column(
        PGUUID(as_uuid=True), ForeignKey("curriculum.section_offerings.id", ondelete="RESTRICT"),
        nullable=True, index=True,
    )
    board_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.boards.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    outcome = Column(String(20), nullable=False, server_default="OPEN")
    supervisor_recommended_at = Column(DateTime(timezone=True), nullable=True)
    supervisor_recommended_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    decision_note = Column(Text, nullable=True)
    decided_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class FYDPMark(Base):
    __tablename__ = "marks"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", "student_id", "evaluator_role", "co_code", name="uq_fydp_mark",
        ),
        CheckConstraint(
            "evaluator_role IN ('SUPERVISOR', 'EXAMINER')", name="ck_fydp_mark_role",
        ),
        CheckConstraint("marks >= 0", name="ck_fydp_mark_non_negative"),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    attempt_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.attempts.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    student_id = Column(
        PGUUID(as_uuid=True), ForeignKey("assessment.students.id", ondelete="RESTRICT"),
        nullable=False,
    )
    evaluator_role = Column(String(20), nullable=False)
    co_code = Column(String(20), nullable=False)
    marks = Column(Numeric(6, 2), nullable=False)
    entered_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class FYDPDeliverable(Base):
    __tablename__ = "deliverables"
    __table_args__ = (
        UniqueConstraint("group_id", "phase", "code", name="uq_fydp_deliverable"),
        CheckConstraint(f"phase IN {_PHASES}", name="ck_fydp_deliverable_phase"),
        CheckConstraint(
            "status IN ('SUBMITTED', 'ACCEPTED', 'RETURNED')", name="ck_fydp_deliverable_status",
        ),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    group_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.groups.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    phase = Column(String(20), nullable=False)
    code = Column(String(60), nullable=False)
    url = Column(String(1000), nullable=False)
    note = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, server_default="SUBMITTED")
    submitted_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    submitted_at = _created()
    reviewed_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_comment = Column(Text, nullable=True)
    updated_at = _updated()


class FYDPSupervisionMeeting(Base):
    __tablename__ = "supervision_meetings"
    __table_args__ = (
        CheckConstraint(f"phase IN {_PHASES}", name="ck_fydp_meeting_phase"),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    group_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.groups.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    phase = Column(String(20), nullable=False)
    met_on = Column(Date, nullable=False)
    # [{"item": "Scope refinement", "done": true}, ...] — items from the policy
    checklist = Column(JSONB, nullable=False, server_default=sa.text("'[]'::jsonb"))
    notes = Column(Text, nullable=True)
    recorded_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()


class FYDPReadinessCheck(Base):
    """The Pre-Defense readiness check for one Pre-Defense attempt."""

    __tablename__ = "readiness_checks"
    __table_args__ = (
        UniqueConstraint("attempt_id", name="uq_fydp_readiness_attempt"),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    attempt_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.attempts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # {"100% system functionality": true, ...} — items from the policy
    checklist = Column(JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"))
    plagiarism_pct = Column(Numeric(5, 2), nullable=True)
    ai_content_pct = Column(Numeric(5, 2), nullable=True)
    report_url = Column(String(1000), nullable=True)
    checked_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class FYDPResearchOutput(Base):
    """Optional: papers and conference submissions that grew out of the project."""

    __tablename__ = "research_outputs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('JOURNAL', 'CONFERENCE', 'OTHER')", name="ck_fydp_research_kind",
        ),
        CheckConstraint(
            "status IN ('PLANNED', 'SUBMITTED', 'ACCEPTED', 'PUBLISHED', 'REJECTED')",
            name="ck_fydp_research_status",
        ),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    group_id = Column(
        PGUUID(as_uuid=True), ForeignKey("fydp.groups.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    kind = Column(String(20), nullable=False)
    title = Column(String(500), nullable=False)
    venue = Column(String(300), nullable=True)
    status = Column(String(20), nullable=False, server_default="PLANNED")
    url = Column(String(1000), nullable=True)
    year = Column(Integer, nullable=True)
    created_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class FYDPCompiledAssessment(Base):
    """Which assessment in a course offering holds the compiled FYDP marks for a CO."""

    __tablename__ = "compiled_assessments"
    __table_args__ = (
        UniqueConstraint("section_offering_id", "co_code", name="uq_fydp_compiled_offering_co"),
        {"schema": "fydp"},
    )

    id = _id()
    organization_id = _org()
    section_offering_id = Column(
        PGUUID(as_uuid=True), ForeignKey("curriculum.section_offerings.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    co_code = Column(String(20), nullable=False)
    assessment_id = Column(
        PGUUID(as_uuid=True), ForeignKey("assessment.assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    compiled_by_user_id = Column(PGUUID(as_uuid=True), nullable=True)
    created_at = _created()


class FYDPCompiledQuestion(Base):
    """A marksheet column written by compiling FYDP marks: one per phase, CO and evaluator.

    The per-student result views (My Results, the public lookup, the report PDFs) read the
    marksheet, so each student's FYDP marks are written there as well as into assessments.
    """

    __tablename__ = "compiled_marksheet_questions"
    __table_args__ = {"schema": "fydp"}

    id = _id()
    organization_id = _org()
    section_offering_id = Column(
        PGUUID(as_uuid=True), ForeignKey("curriculum.section_offerings.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    question_id = Column(
        PGUUID(as_uuid=True),
        ForeignKey("assessment.marksheet_questions.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    created_at = _created()
