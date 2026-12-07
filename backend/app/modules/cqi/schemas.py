from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GapPlanInfo(BaseModel):
    """The section's latest improvement plan, as far as it concerns this gap's CO."""
    plan_id: UUID
    made_at: datetime
    # Interventions the plan proposes for this CO, and how many the teacher accepted.
    co_interventions: int
    co_accepted: int


class COAttainmentGapResponse(BaseModel):
    id: UUID
    organization_id: UUID
    section_offering_id: UUID
    course_outcome_id: UUID
    attainment_pct: Decimal
    average_score_pct: Decimal
    threshold_pct: Decimal
    students_above_threshold: int
    total_students: int
    status: str
    detected_at: datetime
    resolved_at: datetime | None
    waived_by_user_id: UUID | None
    waiver_reason: str | None
    # Names for display; filled by the list endpoints.
    course_id: UUID | None = None
    course_code: str | None = None
    course_title: str | None = None
    section_name: str | None = None
    batch_name: str | None = None
    academic_term_id: UUID | None = None
    term_name: str | None = None
    program_id: UUID | None = None
    program_acronym: str | None = None
    co_code: str | None = None
    co_statement: str | None = None
    teachers: list[str] = []
    waived_by_name: str | None = None
    plan: GapPlanInfo | None = None
    model_config = ConfigDict(from_attributes=True)


class POAttainmentGapResponse(BaseModel):
    id: UUID
    organization_id: UUID
    program_id: UUID
    academic_term_id: UUID
    program_outcome_id: UUID
    aggregate_attainment_pct: Decimal
    threshold_pct: Decimal
    contributing_offering_count: int
    attained_offering_count: int
    status: str
    detected_at: datetime
    resolved_at: datetime | None
    waived_by_user_id: UUID | None
    waiver_reason: str | None
    program_acronym: str | None = None
    term_name: str | None = None
    po_code: str | None = None
    po_statement: str | None = None
    waived_by_name: str | None = None
    model_config = ConfigDict(from_attributes=True)


class POGapSection(BaseModel):
    """One section that measured a PO in the gap's program and term."""
    section_offering_id: UUID
    course_code: str
    course_title: str
    section_name: str
    batch_name: str
    attainment_pct: Decimal
    students_above_threshold: int
    total_students: int
    is_attained: bool
    # Unresolved CO gaps (open or addressed) in this section.
    open_co_gaps: int


class GapWaiveRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=2000)


class GapStatusCounts(BaseModel):
    open: int = 0
    addressed: int = 0
    closed: int = 0
    waived: int = 0


class CQISummary(BaseModel):
    """Program-level CQI posture for a term (or for all terms when unfiltered)."""
    program_id: UUID | None
    academic_term_id: UUID | None
    co_gaps: GapStatusCounts
    po_gaps: GapStatusCounts


class FilterProgram(BaseModel):
    id: UUID
    acronym: str
    title: str


class FilterTerm(BaseModel):
    id: UUID
    name: str
    start_date: date


class CQIFilters(BaseModel):
    """Programs and terms that have gaps the user may see, newest term first."""
    programs: list[FilterProgram]
    terms: list[FilterTerm]
    can_waive: bool
