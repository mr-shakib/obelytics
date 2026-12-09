from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

DOCUMENT_TYPES = (
    "POLICY", "PLAN", "MINUTES", "NOTICE", "REPORT", "RECORD", "SURVEY", "CERTIFICATE", "OTHER",
)
DocumentType = Literal[
    "POLICY", "PLAN", "MINUTES", "NOTICE", "REPORT", "RECORD", "SURVEY", "CERTIFICATE", "OTHER",
]
EvidenceStatus = Literal["PENDING_REVIEW", "VERIFIED", "REJECTED"]
# MET: enough verified, current evidence. PARTIAL: some, fewer than required.
# PENDING: evidence waits for review.
# EXPIRED: the only verified evidence is past its validity date. MISSING: nothing usable.
CoverageStatus = Literal["MET", "PARTIAL", "PENDING", "EXPIRED", "MISSING"]
ExpiryState = Literal["EXPIRED", "EXPIRING"]

ACADEMIC_YEAR_PATTERN = r"^\d{4}(-\d{2}(\d{2})?)?$"


def _strip(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


# ── Frameworks, standards, criteria ──────────────────────────────────────────

class FrameworkCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        return v.strip().upper()


class FrameworkUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class StandardCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=300)
    order_index: int | None = None


class StandardUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=20)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    order_index: int | None = None


class CriterionCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=500)
    guidance: str | None = None
    min_evidence: int = Field(default=1, ge=1, le=20)
    order_index: int | None = None


class CriterionUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=20)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    guidance: str | None = None
    min_evidence: int | None = Field(default=None, ge=1, le=20)
    order_index: int | None = None


class CoverageCounts(BaseModel):
    verified: int = 0
    pending: int = 0
    rejected: int = 0
    expired: int = 0


class CriterionResponse(BaseModel):
    id: UUID
    standard_id: UUID
    code: str
    title: str
    guidance: str | None
    min_evidence: int
    order_index: int
    coverage: CoverageStatus
    counts: CoverageCounts
    # Open work-plan activities (planned or in progress) that serve this criterion.
    planned: int = 0


class StandardResponse(BaseModel):
    id: UUID
    framework_id: UUID
    code: str
    title: str
    order_index: int
    criteria: list[CriterionResponse]
    met: int
    total: int


class FrameworkSummary(BaseModel):
    id: UUID
    code: str
    name: str
    description: str | None
    standards: int
    criteria: int
    met: int
    partial: int
    pending: int
    expired: int
    missing: int
    readiness_pct: float
    # Criteria not met that no open activity of the work plan addresses.
    unplanned_gaps: int = 0


class FrameworkDetail(FrameworkSummary):
    standard_list: list[StandardResponse]


# ── Evidence ─────────────────────────────────────────────────────────────────

class EvidenceUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    document_type: DocumentType | None = None
    department_id: UUID | None = None
    academic_year: str | None = Field(default=None, pattern=ACADEMIC_YEAR_PATTERN)
    valid_until: date | None = None

    @field_validator("description")
    @classmethod
    def _description(cls, v: str | None) -> str | None:
        return _strip(v)


class EvidenceLinksUpdate(BaseModel):
    criterion_ids: list[UUID] = Field(max_length=200)


class EvidenceReject(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class EvidenceVerify(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class EvidenceVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_no: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    note: str | None
    uploaded_by: UUID | None
    uploaded_by_name: str | None = None
    uploaded_at: datetime


class LinkedCriterion(BaseModel):
    id: UUID
    code: str
    title: str
    framework_id: UUID
    framework_code: str
    standard_code: str


class EvidenceResponse(BaseModel):
    id: UUID
    title: str
    description: str | None
    document_type: str
    department_id: UUID | None
    department_name: str | None
    owner_user_id: UUID | None
    owner_name: str | None
    academic_year: str | None
    valid_until: date | None
    expiry: ExpiryState | None
    status: EvidenceStatus
    review_note: str | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    current_version: int
    filename: str | None
    size_bytes: int | None
    criteria: list[LinkedCriterion]
    can_edit: bool
    can_review: bool
    created_at: datetime
    updated_at: datetime


class EvidenceHistoryEntry(BaseModel):
    action: str
    actor_name: str | None
    before_status: str | None
    after_status: str | None
    detail: dict | None
    created_at: datetime


class EvidenceDetail(EvidenceResponse):
    versions: list[EvidenceVersionResponse]
    history: list[EvidenceHistoryEntry]


class DownloadLink(BaseModel):
    url: str
    filename: str


class EvidenceCounts(BaseModel):
    total: int
    pending_review: int
    verified: int
    rejected: int
    expired: int
    expiring: int


class IqacMe(BaseModel):
    can_upload: bool
    can_review: bool
    can_manage_framework: bool
    can_manage_plan: bool = False
    can_approve_plan: bool = False
    can_manage_cqi: bool = False
    can_manage_surveys: bool = False
    department_id: UUID | None
    document_types: list[str] = list(DOCUMENT_TYPES)


class DepartmentOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    short_name: str
    # The department's faculty, for grouping; None when it has none.
    faculty_id: UUID | None = None
    faculty_name: str | None = None
    faculty_short_name: str | None = None


# ── Work plan ────────────────────────────────────────────────────────────────

PlanStatus = Literal["DRAFT", "APPROVED", "CLOSED"]
ActivityStatus = Literal["PLANNED", "IN_PROGRESS", "DONE", "CANCELLED"]


class PlanCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    academic_year: str = Field(pattern=ACADEMIC_YEAR_PATTERN)
    description: str | None = None


class PlanUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class ActivityCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    department_id: UUID | None = None
    owner_user_id: UUID | None = None
    start_date: date | None = None
    due_date: date
    criterion_ids: list[UUID] = Field(default_factory=list, max_length=100)


class ActivityUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    department_id: UUID | None = None
    owner_user_id: UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    criterion_ids: list[UUID] | None = Field(default=None, max_length=100)


class ActivityProgress(BaseModel):
    status: ActivityStatus
    note: str | None = Field(default=None, max_length=4000)


class ActivityEvidenceUpdate(BaseModel):
    document_ids: list[UUID] = Field(max_length=50)


class SuggestFromGaps(BaseModel):
    framework_id: UUID
    due_date: date


class ActivityDocument(BaseModel):
    id: UUID
    title: str
    status: EvidenceStatus


class ActivityResponse(BaseModel):
    id: UUID
    plan_id: UUID
    title: str
    description: str | None
    department_id: UUID | None
    department_name: str | None
    owner_user_id: UUID | None
    owner_name: str | None
    start_date: date | None
    due_date: date
    status: ActivityStatus
    overdue: bool
    progress_note: str | None
    completed_at: datetime | None
    criteria: list[LinkedCriterion]
    evidence: list[ActivityDocument]
    # May report progress and attach evidence / may edit the activity itself.
    can_update: bool
    can_edit: bool
    created_at: datetime
    updated_at: datetime


class ActivityDetail(ActivityResponse):
    history: list[EvidenceHistoryEntry]


class PlanCounts(BaseModel):
    total: int = 0
    planned: int = 0
    in_progress: int = 0
    done: int = 0
    cancelled: int = 0
    overdue: int = 0
    progress_pct: float = 0.0


class PlanSummary(BaseModel):
    id: UUID
    title: str
    academic_year: str
    description: str | None
    status: PlanStatus
    approved_by_name: str | None
    approved_at: datetime | None
    counts: PlanCounts
    created_at: datetime


class PlanDetail(PlanSummary):
    activities: list[ActivityResponse]
    can_manage: bool
    can_approve: bool


class SuggestResult(BaseModel):
    created: int
    plan: PlanDetail


class Person(BaseModel):
    id: UUID
    name: str
    email: str
    department_id: UUID | None
    department_name: str | None


# ── CQI register and meetings ────────────────────────────────────────────────

CqiSource = Literal["ATTAINMENT_GAP", "MEETING", "SURVEY", "AUDIT", "EXTERNAL_REVIEW", "OTHER"]
CqiStatus = Literal["IDENTIFIED", "PLANNED", "IMPLEMENTED", "CLOSED", "DROPPED"]
MeetingType = Literal["IQAC_COMMITTEE", "QA_REVIEW", "SELF_ASSESSMENT", "STAKEHOLDER", "OTHER"]


class CqiItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    source: CqiSource = "OTHER"
    po_gap_id: UUID | None = None
    department_id: UUID | None = None
    owner_user_id: UUID | None = None
    due_date: date | None = None
    criterion_ids: list[UUID] = Field(default_factory=list, max_length=100)


class CqiItemUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    department_id: UUID | None = None
    owner_user_id: UUID | None = None
    due_date: date | None = None
    criterion_ids: list[UUID] | None = Field(default=None, max_length=100)


class CqiPlanInput(BaseModel):
    root_cause: str = Field(min_length=5, max_length=4000)
    action_plan: str = Field(min_length=5, max_length=4000)
    due_date: date | None = None


class CqiImplemented(BaseModel):
    note: str | None = Field(default=None, max_length=4000)


class CqiReview(BaseModel):
    effective: bool
    note: str = Field(min_length=5, max_length=4000)


class CqiDrop(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class CqiEvidenceUpdate(BaseModel):
    document_ids: list[UUID] = Field(max_length=50)


class PoGapRef(BaseModel):
    id: UUID
    program_name: str
    term_name: str
    po_code: str
    po_title: str | None
    attainment_pct: float
    threshold_pct: float
    status: str


class AttainmentCheck(BaseModel):
    """The program's attainment of the gap's PO in the latest later term (advisory)."""

    term_name: str | None
    attainment_pct: float
    target_pct: float
    baseline_pct: float | None
    verdict: Literal["MET", "IMPROVED", "NOT_IMPROVED"]
    checked_at: datetime


class CqiItemResponse(BaseModel):
    id: UUID
    number: int
    ref: str
    title: str
    description: str | None
    source: CqiSource
    po_gap: PoGapRef | None
    attainment_check: AttainmentCheck | None = None
    meeting_id: UUID | None
    meeting_title: str | None
    department_id: UUID | None
    department_name: str | None
    owner_user_id: UUID | None
    owner_name: str | None
    due_date: date | None
    overdue: bool
    root_cause: str | None
    action_plan: str | None
    status: CqiStatus
    cycle: int
    implementation_note: str | None
    effectiveness: Literal["EFFECTIVE", "NOT_EFFECTIVE"] | None
    review_note: str | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    closed_at: datetime | None
    criteria: list[LinkedCriterion]
    evidence: list[ActivityDocument]
    # Write the root cause and action, attach evidence, report it done.
    can_work: bool
    # Edit, review effectiveness, close or drop.
    can_manage: bool
    created_at: datetime
    updated_at: datetime


class CqiItemDetail(CqiItemResponse):
    history: list[EvidenceHistoryEntry]


class CqiCounts(BaseModel):
    total: int = 0
    identified: int = 0
    planned: int = 0
    implemented: int = 0
    closed: int = 0
    dropped: int = 0
    overdue: int = 0
    effective: int = 0
    not_effective_reviews: int = 0


class GapCandidate(PoGapRef):
    """A program PO gap no open register item addresses yet."""


class MeetingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    meeting_type: MeetingType = "IQAC_COMMITTEE"
    held_on: date
    location: str | None = Field(default=None, max_length=200)
    agenda: str | None = None
    attendee_user_ids: list[UUID] = Field(default_factory=list, max_length=100)
    guests: str | None = None


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    meeting_type: MeetingType | None = None
    held_on: date | None = None
    location: str | None = Field(default=None, max_length=200)
    agenda: str | None = None
    minutes: str | None = None
    attendee_user_ids: list[UUID] | None = Field(default=None, max_length=100)
    guests: str | None = None


class MeetingFinalize(BaseModel):
    # File the minutes in the evidence vault as a PDF, linked to these criteria.
    file_as_evidence: bool = True
    criterion_ids: list[UUID] = Field(default_factory=list, max_length=20)


class MeetingSummary(BaseModel):
    id: UUID
    title: str
    meeting_type: MeetingType
    held_on: date
    location: str | None
    status: Literal["SCHEDULED", "FINALIZED"]
    attendees: int
    decisions: int
    open_decisions: int


class Attendee(BaseModel):
    id: UUID
    name: str


class MeetingDetail(MeetingSummary):
    agenda: str | None
    minutes: str | None
    attendee_list: list[Attendee]
    guests: str | None
    minutes_document_id: UUID | None
    finalized_by_name: str | None
    finalized_at: datetime | None
    decision_items: list[CqiItemResponse]
    can_manage: bool


# ── Dashboard and annual report ──────────────────────────────────────────────

class ScoreComponent(BaseModel):
    key: str
    label: str
    # 0-100, or None when there is nothing to measure yet (left out of the score).
    value: float | None
    weight: int
    detail: str


class QualityScore(BaseModel):
    """An internal indicator from the IQAC's own records, not a BAC rating."""

    value: float | None
    components: list[ScoreComponent]


class StandardReadiness(BaseModel):
    code: str
    title: str
    met: int
    total: int


class AttentionItem(BaseModel):
    kind: str
    severity: Literal["high", "medium", "low"]
    title: str
    detail: str | None = None
    href: str


class DepartmentQuality(BaseModel):
    id: UUID
    name: str
    verified_documents: int
    pending_documents: int
    open_activities: int
    overdue_activities: int
    open_cqi: int
    overdue_cqi: int


class MeetingRef(BaseModel):
    id: UUID
    title: str
    held_on: date
    status: str


class IqacDashboard(BaseModel):
    academic_year: str
    score: QualityScore
    framework: FrameworkSummary | None
    standards: list[StandardReadiness]
    evidence: EvidenceCounts
    plan: PlanSummary | None
    cqi: CqiCounts
    last_meeting: MeetingRef | None
    next_meeting: MeetingRef | None
    meetings_this_year: int
    attention: list[AttentionItem]
    departments: list[DepartmentQuality]


class AnnualReportFile(BaseModel):
    academic_year: str = Field(pattern=ACADEMIC_YEAR_PATTERN)
    criterion_ids: list[UUID] = Field(default_factory=list, max_length=20)


# ── Stakeholder surveys ──────────────────────────────────────────────────────

SurveyAudience = Literal["STUDENT", "ALUMNI", "EMPLOYER", "FACULTY", "PARENT", "OTHER"]
SurveyStatus = Literal["DRAFT", "OPEN", "CLOSED"]
QuestionKind = Literal["RATING", "CHOICE", "TEXT"]


class QuestionInput(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    kind: QuestionKind = "RATING"
    options: list[str] = Field(default_factory=list, max_length=12)
    required: bool = True


class SurveyCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    audience: SurveyAudience
    academic_year: str = Field(pattern=ACADEMIC_YEAR_PATTERN)
    department_id: UUID | None = None
    closes_on: date | None = None
    # Start from one of the built-in question sets, or give the questions.
    template: str | None = None
    questions: list[QuestionInput] = Field(default_factory=list, max_length=40)


class SurveyUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    audience: SurveyAudience | None = None
    department_id: UUID | None = None
    closes_on: date | None = None
    # Replaces every question; only while the survey is a draft.
    questions: list[QuestionInput] | None = Field(default=None, max_length=40)


class SurveyTemplate(BaseModel):
    key: str
    title: str
    audience: SurveyAudience
    description: str
    questions: list[QuestionInput]


class QuestionResponse(QuestionInput):
    id: UUID
    order_index: int


class SurveySummary(BaseModel):
    id: UUID
    title: str
    description: str | None
    audience: SurveyAudience
    academic_year: str
    department_id: UUID | None
    department_name: str | None
    status: SurveyStatus
    public_token: str
    closes_on: date | None
    opened_at: datetime | None
    closed_at: datetime | None
    responses: int
    # Mean of the rating questions, 1-5, once anyone has answered.
    mean_rating: float | None
    results_document_id: UUID | None
    created_at: datetime


class SurveyDetail(SurveySummary):
    questions: list[QuestionResponse]
    can_manage: bool


class QuestionResult(BaseModel):
    id: UUID
    text: str
    kind: QuestionKind
    answered: int
    mean: float | None = None
    # RATING: counts for 1..5; CHOICE: counts per option, in order.
    distribution: list[int] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    comments: list[str] = Field(default_factory=list)


class SurveyResults(BaseModel):
    survey: SurveySummary
    questions: list[QuestionResult]
    by_day: list[tuple[date, int]]


class SurveyFile(BaseModel):
    criterion_ids: list[UUID] = Field(default_factory=list, max_length=20)


class PublicQuestion(BaseModel):
    id: UUID
    text: str
    kind: QuestionKind
    options: list[str]
    required: bool


class PublicSurvey(BaseModel):
    title: str
    description: str | None
    organization: str
    audience: SurveyAudience
    open: bool
    questions: list[PublicQuestion]


class PublicSubmission(BaseModel):
    answers: dict[UUID, int | str] = Field(max_length=40)
    client_token: str | None = Field(default=None, min_length=8, max_length=64)


# ── Faculties and departments (BAETE and BAC per department) ─────────────────

UNASSIGNED_FACULTY = "unassigned"


class Readiness(BaseModel):
    """Criteria with enough verified, current evidence, out of all criteria."""

    readiness_pct: float
    met: int
    criteria: int


class ProgramRef(BaseModel):
    id: UUID
    acronym: str
    title: str
    engineering: bool


class FacultySummary(BaseModel):
    # A faculty's id, or "unassigned" for the departments that have no faculty yet.
    id: str
    name: str
    short_name: str
    departments: int
    programs: int
    engineering_programs: int
    bac: Readiness | None
    # None when no department of the faculty runs an engineering program, or BAETE is not
    # installed.
    baete: Readiness | None


class DepartmentSummary(BaseModel):
    id: UUID
    name: str
    short_name: str
    programs: list[ProgramRef]
    bac: Readiness | None
    baete: Readiness | None
    pending_documents: int
    open_cqi: int


class FacultyDetail(FacultySummary):
    description: str | None
    department_list: list[DepartmentSummary]


class FacultyRef(BaseModel):
    id: str
    name: str
    short_name: str


class DepartmentRef(BaseModel):
    id: UUID
    name: str
    short_name: str


class PoAttainment(BaseModel):
    code: str
    title: str
    # Mean share of students who attained the PO across the program's sections in the
    # term; None when the PO was not measured that term.
    attainment_pct: float | None
    target_pct: float


class ProgramOutcomes(ProgramRef):
    term: str | None
    outcomes: list[PoAttainment]


class DepartmentAccreditation(BaseModel):
    department: DepartmentRef
    faculty: FacultyRef
    # None until the framework is installed (BAETE: also when the department has no
    # engineering program).
    bac: FrameworkDetail | None
    baete: FrameworkDetail | None
    # The department's engineering programs, with their PO attainment for BAETE.
    programs: list[ProgramOutcomes]
