"""IQAC: quality frameworks (BAC), evidence repository, IQAC roles

Revision ID: 0068_iqac_evidence
Revises: 0067_curriculum_po_target
Create Date: 2026-12-08 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0068_iqac_evidence"
down_revision: Union[str, None] = "0067_curriculum_po_target"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = postgresql.UUID(as_uuid=True)

_PERMISSIONS = [
    ("iqac.read", "View quality standards, criteria coverage and verified evidence"),
    ("iqac.evidence.upload",
     "Upload evidence documents for your department and link them to criteria"),
    ("iqac.evidence.verify",
     "Verify or reject evidence documents; manage every department's evidence"),
    ("iqac.framework.manage", "Install and edit quality frameworks, standards and criteria"),
]
_ALL = [code for code, _ in _PERMISSIONS]
_GRANTS = {
    "Super Admin": _ALL,
    "Program Coordinator": ["iqac.read", "iqac.evidence.upload"],
}
_NEW_ROLES = {
    "IQAC Director": (
        "Leads the IQAC: quality frameworks, evidence review, the institution's quality status",
        _ALL + ["notification.read.own"],
    ),
    "IQAC Officer": (
        "Runs the IQAC's daily work: collects and verifies evidence from every department",
        ["iqac.read", "iqac.evidence.upload", "iqac.evidence.verify", "notification.read.own"],
    ),
    "Department QA Focal Person": (
        "Uploads and maintains their department's quality evidence",
        ["iqac.read", "iqac.evidence.upload", "notification.read.own"],
    ),
    "External Reviewer": (
        "Reads the standards and verified evidence (read-only, e.g. for an accreditation visit)",
        ["iqac.read", "notification.read.own"],
    ),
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


def _user(name: str, nullable: bool = True):
    return sa.Column(name, _UUID, sa.ForeignKey("iam.users.id", ondelete="SET NULL"),
                     nullable=nullable)


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS iqac")

    op.create_table(
        "frameworks",
        _id(), _org(),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        _ts(), _ts("updated_at"),
        sa.UniqueConstraint("organization_id", "code", name="uq_iqac_framework_org_code"),
        schema="iqac",
    )
    op.create_index("ix_iqac_frameworks_organization_id", "frameworks", ["organization_id"],
                    schema="iqac")

    op.create_table(
        "standards",
        _id(), _org(),
        sa.Column("framework_id", _UUID, sa.ForeignKey("iqac.frameworks.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False, server_default="0"),
        _ts(),
        sa.UniqueConstraint("framework_id", "code", name="uq_iqac_standard_framework_code"),
        schema="iqac",
    )
    op.create_index("ix_iqac_standards_organization_id", "standards", ["organization_id"],
                    schema="iqac")
    op.create_index("ix_iqac_standards_framework_id", "standards", ["framework_id"],
                    schema="iqac")

    op.create_table(
        "criteria",
        _id(), _org(),
        sa.Column("standard_id", _UUID, sa.ForeignKey("iqac.standards.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("guidance", sa.Text(), nullable=True),
        sa.Column("min_evidence", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("order_index", sa.Integer(), nullable=False, server_default="0"),
        _ts(),
        sa.UniqueConstraint("standard_id", "code", name="uq_iqac_criterion_standard_code"),
        sa.CheckConstraint("min_evidence >= 1", name="chk_iqac_criterion_min_evidence"),
        schema="iqac",
    )
    op.create_index("ix_iqac_criteria_organization_id", "criteria", ["organization_id"],
                    schema="iqac")
    op.create_index("ix_iqac_criteria_standard_id", "criteria", ["standard_id"], schema="iqac")

    op.create_table(
        "evidence_documents",
        _id(), _org(),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("document_type", sa.String(30), nullable=False),
        sa.Column("department_id", _UUID,
                  sa.ForeignKey("org.departments.id", ondelete="SET NULL"), nullable=True),
        _user("owner_user_id"),
        sa.Column("academic_year", sa.String(20), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("review_note", sa.Text(), nullable=True),
        _user("reviewed_by"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        _ts(), _ts("updated_at"),
        sa.CheckConstraint("status IN ('PENDING_REVIEW','VERIFIED','REJECTED')",
                           name="chk_iqac_evidence_status"),
        schema="iqac",
    )
    for column in ("organization_id", "department_id", "owner_user_id"):
        op.create_index(f"ix_iqac_evidence_documents_{column}", "evidence_documents", [column],
                        schema="iqac")
    op.create_index("ix_iqac_evidence_org_status", "evidence_documents",
                    ["organization_id", "status"], schema="iqac")

    op.create_table(
        "evidence_versions",
        _id(), _org(),
        sa.Column("document_id", _UUID,
                  sa.ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(300), nullable=False),
        sa.Column("content_type", sa.String(150), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(400), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        _user("uploaded_by"),
        _ts("uploaded_at"),
        sa.UniqueConstraint("document_id", "version_no", name="uq_iqac_evidence_version_no"),
        schema="iqac",
    )
    op.create_index("ix_iqac_evidence_versions_organization_id", "evidence_versions",
                    ["organization_id"], schema="iqac")
    op.create_index("ix_iqac_evidence_versions_document_id", "evidence_versions",
                    ["document_id"], schema="iqac")
    op.create_index("ix_iqac_evidence_versions_org_sha", "evidence_versions",
                    ["organization_id", "sha256"], schema="iqac")

    op.create_table(
        "evidence_links",
        _id(), _org(),
        sa.Column("document_id", _UUID,
                  sa.ForeignKey("iqac.evidence_documents.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("criterion_id", _UUID, sa.ForeignKey("iqac.criteria.id", ondelete="CASCADE"),
                  nullable=False),
        _user("linked_by"),
        _ts(),
        sa.UniqueConstraint("document_id", "criterion_id", name="uq_iqac_evidence_link"),
        schema="iqac",
    )
    for column in ("organization_id", "document_id", "criterion_id"):
        op.create_index(f"ix_iqac_evidence_links_{column}", "evidence_links", [column],
                        schema="iqac")

    # ── Permissions and roles ─────────────────────────────────────────────────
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
    # The new roles, in every organization that already has the standard roles.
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
    op.execute(
        sa.text(
            """
            DELETE FROM iam.role_permissions rp
            USING iam.permissions p
            WHERE rp.permission_id = p.id AND p.code = ANY(:codes)
            """
        ).bindparams(codes=_ALL)
    )
    op.execute(sa.text("DELETE FROM iam.permissions WHERE code = ANY(:codes)").bindparams(
        codes=_ALL))
    for table in ("evidence_links", "evidence_versions", "evidence_documents", "criteria",
                  "standards", "frameworks"):
        op.drop_table(table, schema="iqac")
    op.execute("DROP SCHEMA IF EXISTS iqac")
