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
    department_id: UUID | None
    document_types: list[str] = list(DOCUMENT_TYPES)


class DepartmentOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    short_name: str
