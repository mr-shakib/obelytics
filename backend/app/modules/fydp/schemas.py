from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.fydp.guidebook import Checkpoint, EvaluatorRole, Phase, PolicyRules

Stage = Literal[
    "PROPOSAL", "TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE",
    "COMPLETED", "WITHDRAWN",
]
Outcome = Literal["OPEN", "APPROVED", "REVISION", "MAKE_UP", "NEXT_TERM", "CANCELLED"]
BoardRole = Literal["CHAIR", "INTERNAL_EVALUATOR", "EXTERNAL_EXAMINER"]
BoardCheckpoint = Literal["TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE"]


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Policy ────────────────────────────────────────────────────────────────────

class PhaseSummary(BaseModel):
    code: Phase
    name: str
    total_marks: Decimal
    pass_mark: Decimal


class PolicyResponse(_ORM):
    id: UUID
    version: str
    title: str
    effective_date: date | None
    is_active: bool
    rules: PolicyRules
    phases: list[PhaseSummary]


# ── People ────────────────────────────────────────────────────────────────────

class PersonRef(BaseModel):
    id: UUID
    full_name: str | None
    email: str | None = None
    designation: str | None = None


class StudentRef(BaseModel):
    id: UUID
    student_id_number: str
    full_name: str
    in_group_code: str | None = None


class MemberResponse(BaseModel):
    student_id: UUID
    student_id_number: str
    full_name: str
    status: Literal["ACTIVE", "WITHDRAWN"]


# ── Groups ────────────────────────────────────────────────────────────────────

class GroupCreate(BaseModel):
    program_id: UUID
    batch_id: UUID | None = None
    code: str | None = Field(default=None, max_length=30)
    title: str = Field(min_length=3, max_length=300)
    problem_statement: str | None = None
    supervisor_user_id: UUID | None = None
    co_supervisor_user_id: UUID | None = None
    academic_term_id: UUID | None = None
    student_ids: list[UUID] = Field(default_factory=list)


class GroupUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=300)
    problem_statement: str | None = None
    batch_id: UUID | None = None
    supervisor_user_id: UUID | None = None
    co_supervisor_user_id: UUID | None = None


class MemberAdd(BaseModel):
    student_id: UUID


class GroupSummary(BaseModel):
    id: UUID
    code: str
    title: str
    program_id: UUID
    stage: Stage
    supervisor: PersonRef | None
    member_count: int
    current_attempt_id: UUID | None
    current_attempt_no: int | None
    current_term_id: UUID | None
    blocker_count: int | None
    updated_at: datetime


class AttemptResponse(_ORM):
    id: UUID
    group_id: UUID
    checkpoint: Checkpoint
    attempt_no: int
    academic_term_id: UUID | None
    section_offering_id: UUID | None
    board_id: UUID | None
    outcome: Outcome
    supervisor_recommended_at: datetime | None
    decision_note: str | None
    decided_by_user_id: UUID | None
    decided_at: datetime | None
    created_at: datetime


class DeliverableResponse(_ORM):
    id: UUID
    phase: Phase
    code: str
    url: str
    note: str | None
    status: Literal["SUBMITTED", "ACCEPTED", "RETURNED"]
    submitted_by_user_id: UUID | None
    submitted_at: datetime
    reviewed_by_user_id: UUID | None
    reviewed_at: datetime | None
    review_comment: str | None


class MeetingChecklistItem(BaseModel):
    item: str
    done: bool


class MeetingResponse(_ORM):
    id: UUID
    phase: Phase
    met_on: date
    checklist: list[MeetingChecklistItem]
    notes: str | None
    recorded_by_user_id: UUID | None
    created_at: datetime


class ResearchOutputResponse(_ORM):
    id: UUID
    kind: Literal["JOURNAL", "CONFERENCE", "OTHER"]
    title: str
    venue: str | None
    status: Literal["PLANNED", "SUBMITTED", "ACCEPTED", "PUBLISHED", "REJECTED"]
    url: str | None
    year: int | None
    created_at: datetime


class StudentStandingResponse(BaseModel):
    student_id: UUID
    total: Decimal
    complete: bool
    passed: bool


class GateResponse(BaseModel):
    checkpoint: Checkpoint
    passed: bool
    blockers: list[str]
    total_marks: Decimal | None = None
    pass_mark: Decimal | None = None
    students: list[StudentStandingResponse] = Field(default_factory=list)


class PhaseMarksSummary(BaseModel):
    """A student's marks for one examined phase (latest decided attempt)."""

    phase: Phase
    attempt_id: UUID
    outcome: Outcome
    student_id: UUID
    supervisor_total: Decimal
    examiner_total: Decimal
    total: Decimal
    total_marks: Decimal


class GroupDetail(BaseModel):
    id: UUID
    code: str
    title: str
    problem_statement: str | None
    program_id: UUID
    batch_id: UUID | None
    policy_id: UUID
    policy_version: str
    stage: Stage
    supervisor: PersonRef | None
    co_supervisor: PersonRef | None
    members: list[MemberResponse]
    attempts: list[AttemptResponse]
    current_attempt_id: UUID | None
    gate: GateResponse | None
    deliverables: list[DeliverableResponse]
    meetings: list[MeetingResponse]
    research_outputs: list[ResearchOutputResponse]
    phase_marks: list[PhaseMarksSummary]
    can_manage: bool
    is_supervisor: bool
    created_at: datetime
    updated_at: datetime


# ── Attempts ──────────────────────────────────────────────────────────────────

class AttemptUpdate(BaseModel):
    academic_term_id: UUID | None = None
    section_offering_id: UUID | None = None
    board_id: UUID | None = None


class DecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    note: str | None = Field(default=None, max_length=4000)
    # Term for the attempt this decision opens (the next checkpoint, or the retry).
    next_academic_term_id: UUID | None = None


class DecisionResponse(BaseModel):
    attempt: AttemptResponse
    next_attempt: AttemptResponse | None
    stage: Stage


class MarkEntry(BaseModel):
    student_id: UUID
    evaluator_role: EvaluatorRole
    co_code: str
    marks: Decimal = Field(ge=0)


class MarksUpsert(BaseModel):
    entries: list[MarkEntry] = Field(min_length=1)


class MarkColumn(BaseModel):
    evaluator_role: EvaluatorRole
    co_code: str
    po_code: str
    max_marks: Decimal
    can_edit: bool


class MarkRow(BaseModel):
    student_id: UUID
    student_id_number: str
    full_name: str
    # "SUPERVISOR:CO1" -> marks
    marks: dict[str, Decimal]
    supervisor_total: Decimal
    examiner_total: Decimal
    total: Decimal


class MarksGrid(BaseModel):
    attempt_id: UUID
    phase: Phase
    locked: bool
    columns: list[MarkColumn]
    rows: list[MarkRow]
    total_marks: Decimal
    pass_mark: Decimal


class ReadinessUpsert(BaseModel):
    checklist: dict[str, bool]
    plagiarism_pct: Decimal | None = Field(default=None, ge=0, le=100)
    ai_content_pct: Decimal | None = Field(default=None, ge=0, le=100)
    report_url: str | None = Field(default=None, max_length=1000)


class ReadinessResponse(_ORM):
    id: UUID
    attempt_id: UUID
    checklist: dict[str, bool]
    plagiarism_pct: Decimal | None
    ai_content_pct: Decimal | None
    report_url: str | None
    checked_by_user_id: UUID | None
    updated_at: datetime


# ── Deliverables, meetings, research ─────────────────────────────────────────

class DeliverableSubmit(BaseModel):
    phase: Phase
    code: str = Field(max_length=60)
    url: str = Field(min_length=8, max_length=1000, pattern=r"^https?://")
    note: str | None = Field(default=None, max_length=2000)


class DeliverableReview(BaseModel):
    status: Literal["ACCEPTED", "RETURNED"]
    comment: str | None = Field(default=None, max_length=2000)


class MeetingCreate(BaseModel):
    phase: Phase
    met_on: date
    checklist: list[MeetingChecklistItem] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=4000)


class ResearchOutputCreate(BaseModel):
    kind: Literal["JOURNAL", "CONFERENCE", "OTHER"]
    title: str = Field(min_length=3, max_length=500)
    venue: str | None = Field(default=None, max_length=300)
    status: Literal["PLANNED", "SUBMITTED", "ACCEPTED", "PUBLISHED", "REJECTED"] = "PLANNED"
    url: str | None = Field(default=None, max_length=1000)
    year: int | None = Field(default=None, ge=1990, le=2100)


# ── Boards ────────────────────────────────────────────────────────────────────

class BoardMemberIn(BaseModel):
    user_id: UUID
    member_role: BoardRole


class BoardCreate(BaseModel):
    program_id: UUID
    academic_term_id: UUID | None = None
    checkpoint: BoardCheckpoint
    name: str = Field(min_length=2, max_length=200)
    scheduled_at: datetime | None = None
    venue: str | None = Field(default=None, max_length=200)
    members: list[BoardMemberIn] = Field(default_factory=list)


class BoardMembersReplace(BaseModel):
    members: list[BoardMemberIn]


class BoardMemberResponse(BaseModel):
    user_id: UUID
    member_role: BoardRole
    full_name: str | None
    email: str | None


class BoardAttemptRef(BaseModel):
    attempt_id: UUID
    group_id: UUID
    group_code: str
    group_title: str
    attempt_no: int
    outcome: Outcome


class BoardResponse(BaseModel):
    id: UUID
    program_id: UUID
    academic_term_id: UUID | None
    checkpoint: BoardCheckpoint
    name: str
    scheduled_at: datetime | None
    venue: str | None
    members: list[BoardMemberResponse]
    attempts: list[BoardAttemptRef]


# ── OBE link ──────────────────────────────────────────────────────────────────

class CompileReport(BaseModel):
    section_offering_id: UUID
    assessments_written: int
    marksheet_columns_written: int
    students_compiled: int
    members_not_enrolled: list[StudentRef]
    enrolled_without_fydp_marks: list[StudentRef]


class ApplyOutcomesRequest(BaseModel):
    curriculum_id: UUID
    course_id: UUID


class ApplyOutcomesReport(BaseModel):
    cos_created: list[str]
    cos_existing: list[str]
    po_mappings: int
    po_kept: list[str]
    bloom_levels: int
    knowledge_profiles: int
    complex_problems: int
    complex_activities: int
    missing_reference: list[str]


# ── Lookups ───────────────────────────────────────────────────────────────────

class ProgramRef(BaseModel):
    id: UUID
    title: str
    acronym: str


class TermRef(BaseModel):
    id: UUID
    name: str
    status: str


class FYDPCourseRef(BaseModel):
    curriculum_id: UUID
    curriculum_name: str
    course_id: UUID
    course_code: str
    course_title: str
    co_count: int


class FYDPOfferingRef(BaseModel):
    id: UUID
    label: str
    course_id: UUID
    curriculum_id: UUID
    academic_term_id: UUID
    enrolled: int
    result_status: str | None
