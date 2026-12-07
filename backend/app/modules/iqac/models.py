"""
IQAC: quality frameworks (standards and criteria) and the evidence repository.

A framework (BAC, or one the organization defines) is data, not code: each
organization keeps its own copy of the standards and criteria and may edit them.
Evidence documents are uploaded once, kept as numbered versions, and linked to as
many criteria as they support. A document is PENDING_REVIEW until an IQAC reviewer
verifies or rejects it; a new version sends it back to review. Coverage (which
criteria have verified, current evidence) is computed on read, never stored.
"""
import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID

from app.core.database import Base

EVIDENCE_STATUSES = ("PENDING_REVIEW", "VERIFIED", "REJECTED")

_UUID = PGUUID(as_uuid=True)


def _id():
    return Column(_UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _org():
    return Column(
        _UUID, ForeignKey("org.organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )


def _created():
    return Column(DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _updated():
    return Column(
        DateTime(timezone=True), nullable=False, server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )


class QualityFramework(Base):
    __tablename__ = "frameworks"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_iqac_framework_org_code"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    code = Column(String(20), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    created_at = _created()
    updated_at = _updated()


class QualityStandard(Base):
    __tablename__ = "standards"
    __table_args__ = (
        UniqueConstraint("framework_id", "code", name="uq_iqac_standard_framework_code"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    framework_id = Column(
        _UUID, ForeignKey("iqac.frameworks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code = Column(String(20), nullable=False)
    title = Column(String(300), nullable=False)
    order_index = Column(Integer, nullable=False, server_default="0")
    created_at = _created()


class QualityCriterion(Base):
    __tablename__ = "criteria"
    __table_args__ = (
        UniqueConstraint("standard_id", "code", name="uq_iqac_criterion_standard_code"),
        CheckConstraint("min_evidence >= 1", name="chk_iqac_criterion_min_evidence"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    standard_id = Column(
        _UUID, ForeignKey("iqac.standards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code = Column(String(20), nullable=False)
    title = Column(String(500), nullable=False)
    # What a reviewer expects to see, e.g. "Approved policy; committee notice".
    guidance = Column(Text, nullable=True)
    # Verified, current documents needed before the criterion counts as met.
    min_evidence = Column(Integer, nullable=False, server_default="1")
    order_index = Column(Integer, nullable=False, server_default="0")
    created_at = _created()


class EvidenceDocument(Base):
    __tablename__ = "evidence_documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING_REVIEW','VERIFIED','REJECTED')", name="chk_iqac_evidence_status"
        ),
        Index("ix_iqac_evidence_org_status", "organization_id", "status"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    title = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    document_type = Column(String(30), nullable=False)
    # NULL: institution-wide (applies to every department).
    department_id = Column(
        _UUID, ForeignKey("org.departments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    owner_user_id = Column(
        _UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    academic_year = Column(String(20), nullable=True)
    valid_until = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, server_default="PENDING_REVIEW")
    review_note = Column(Text, nullable=True)
    reviewed_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    current_version = Column(Integer, nullable=False, server_default="1")
    archived_at = Column(DateTime(timezone=True), nullable=True)
    created_at = _created()
    updated_at = _updated()


class EvidenceVersion(Base):
    __tablename__ = "evidence_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version_no", name="uq_iqac_evidence_version_no"),
        Index("ix_iqac_evidence_versions_org_sha", "organization_id", "sha256"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    document_id = Column(
        _UUID, ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"), nullable=False,
        index=True,
    )
    version_no = Column(Integer, nullable=False)
    filename = Column(String(300), nullable=False)
    content_type = Column(String(150), nullable=False)
    size_bytes = Column(BigInteger, nullable=False)
    sha256 = Column(String(64), nullable=False)
    storage_key = Column(String(400), nullable=False)
    note = Column(Text, nullable=True)
    uploaded_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    uploaded_at = _created()


class EvidenceLink(Base):
    __tablename__ = "evidence_links"
    __table_args__ = (
        UniqueConstraint("document_id", "criterion_id", name="uq_iqac_evidence_link"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    document_id = Column(
        _UUID, ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"), nullable=False,
        index=True,
    )
    criterion_id = Column(
        _UUID, ForeignKey("iqac.criteria.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    created_at = _created()


# ── Work plan ─────────────────────────────────────────────────────────────────
#
# The IQAC's annual plan: activities, each with an owner, a department, a due date and
# the criteria it serves. An activity is DONE only with evidence attached as proof.
# "Overdue" is not stored: an open activity past its due date is overdue.

PLAN_STATUSES = ("DRAFT", "APPROVED", "CLOSED")
ACTIVITY_STATUSES = ("PLANNED", "IN_PROGRESS", "DONE", "CANCELLED")


class WorkPlan(Base):
    __tablename__ = "work_plans"
    __table_args__ = (
        UniqueConstraint("organization_id", "academic_year", name="uq_iqac_plan_org_year"),
        CheckConstraint("status IN ('DRAFT','APPROVED','CLOSED')", name="chk_iqac_plan_status"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    title = Column(String(200), nullable=False)
    academic_year = Column(String(20), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, server_default="DRAFT")
    approved_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    created_at = _created()
    updated_at = _updated()


class PlanActivity(Base):
    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PLANNED','IN_PROGRESS','DONE','CANCELLED')",
            name="chk_iqac_activity_status",
        ),
        CheckConstraint("start_date IS NULL OR start_date <= due_date",
                        name="chk_iqac_activity_dates"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    plan_id = Column(
        _UUID, ForeignKey("iqac.work_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    department_id = Column(
        _UUID, ForeignKey("org.departments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    owner_user_id = Column(
        _UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    start_date = Column(Date, nullable=True)
    due_date = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, server_default="PLANNED")
    progress_note = Column(Text, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    created_at = _created()
    updated_at = _updated()


class ActivityCriterion(Base):
    __tablename__ = "activity_criteria"
    __table_args__ = (
        UniqueConstraint("activity_id", "criterion_id", name="uq_iqac_activity_criterion"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    activity_id = Column(
        _UUID, ForeignKey("iqac.activities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    criterion_id = Column(
        _UUID, ForeignKey("iqac.criteria.id", ondelete="CASCADE"), nullable=False, index=True
    )


class ActivityEvidence(Base):
    __tablename__ = "activity_evidence"
    __table_args__ = (
        UniqueConstraint("activity_id", "document_id", name="uq_iqac_activity_evidence"),
        {"schema": "iqac"},
    )

    id = _id()
    organization_id = _org()
    activity_id = Column(
        _UUID, ForeignKey("iqac.activities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id = Column(
        _UUID, ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"), nullable=False,
        index=True,
    )
    attached_by = Column(_UUID, ForeignKey("iam.users.id", ondelete="SET NULL"), nullable=True)
    created_at = _created()
