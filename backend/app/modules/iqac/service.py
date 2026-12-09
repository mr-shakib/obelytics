"""IQAC frameworks and the evidence repository."""
import hashlib
import json
import posixpath
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import settings
from app.modules.audit.models import AuditLog
from app.modules.audit.writer import write_audit_log
from app.modules.iam.models import User
from app.modules.iqac import bac, baete
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.exceptions import (
    ConflictError,
    ForbiddenError,
    InvalidError,
    NotFoundError,
    StorageFailedError,
)
from app.modules.iqac.models import (
    EvidenceDocument,
    EvidenceLink,
    EvidenceVersion,
    QualityCriterion,
    QualityFramework,
    QualityStandard,
)
from app.modules.iqac.schemas import (
    DOCUMENT_TYPES,
    CoverageCounts,
    CriterionCreate,
    CriterionResponse,
    CriterionUpdate,
    DepartmentOption,
    DownloadLink,
    EvidenceCounts,
    EvidenceDetail,
    EvidenceHistoryEntry,
    EvidenceResponse,
    EvidenceUpdate,
    EvidenceVersionResponse,
    FrameworkCreate,
    FrameworkDetail,
    FrameworkSummary,
    FrameworkUpdate,
    LinkedCriterion,
    StandardCreate,
    StandardResponse,
    StandardUpdate,
)
from app.modules.iqac.workplan import planned_by_criterion
from app.modules.org.models import Department, Faculty

MAX_FILE_BYTES = 10 * 1024 * 1024  # Cloudinary's limit for raw files on the free plan
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".txt",
    ".png", ".jpg", ".jpeg",
}
EXPIRING_DAYS = 60

_ENTITY = "iqac_evidence"
_FRAMEWORK_ENTITY = "iqac_framework"


def _today() -> date:
    return datetime.now(UTC).date()


def expiry_state(valid_until: date | None, today: date | None = None) -> str | None:
    if valid_until is None:
        return None
    today = today or _today()
    if valid_until < today:
        return "EXPIRED"
    if valid_until <= today + timedelta(days=EXPIRING_DAYS):
        return "EXPIRING"
    return None


def coverage_status(counts: CoverageCounts, min_evidence: int) -> str:
    if counts.verified >= min_evidence:
        return "MET"
    if counts.pending:
        return "PENDING"
    if counts.verified:
        return "PARTIAL"
    if counts.expired:
        return "EXPIRED"
    return "MISSING"


def count_document(n: CoverageCounts, doc_status: str, valid_until: date | None, today: date) -> None:
    """Add one linked document to a criterion's counts."""
    if doc_status == "VERIFIED":
        if valid_until is not None and valid_until < today:
            n.expired += 1
        else:
            n.verified += 1
    elif doc_status == "PENDING_REVIEW":
        n.pending += 1
    else:
        n.rejected += 1


def _order_key(code: str) -> tuple:
    """'10-2' sorts after '9-4' and '1-10' after '1-9'."""
    return tuple(int(p) if p.isdigit() else p for p in code.replace(".", "-").split("-"))


class IqacService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def departments(self, access: IqacAccess) -> list[DepartmentOption]:
        """Active departments with their (active) faculty, in faculty order then by name;
        departments without a faculty come last."""
        rows = (await self.session.execute(
            select(Department, Faculty)
            .outerjoin(Faculty, and_(Faculty.id == Department.faculty_id, Faculty.status == "ACTIVE"))
            .where(Department.organization_id == access.org_id, Department.status == "ACTIVE")
            .order_by(Faculty.id.is_(None), Faculty.order_index, Faculty.name, Department.name)
        )).all()
        return [
            DepartmentOption(
                id=d.id, name=d.name, short_name=d.short_name,
                faculty_id=f.id if f else None, faculty_name=f.name if f else None,
                faculty_short_name=f.short_name if f else None,
            )
            for d, f in rows
        ]

    # ── Frameworks ───────────────────────────────────────────────────────────

    async def list_frameworks(
        self, access: IqacAccess, department_id: UUID | None = None
    ) -> list[FrameworkSummary]:
        frameworks = (await self.session.scalars(
            select(QualityFramework)
            .where(QualityFramework.organization_id == access.org_id)
            .order_by(QualityFramework.created_at)
        )).all()
        result = []
        for fw in frameworks:
            detail = await self.framework_detail(access, fw.id, department_id)
            result.append(FrameworkSummary(**detail.model_dump(exclude={"standard_list"})))
        return result

    async def framework_detail(
        self, access: IqacAccess, framework_id: UUID, department_id: UUID | None = None
    ) -> FrameworkDetail:
        fw = await self._framework(access, framework_id)
        standards = (await self.session.scalars(
            select(QualityStandard).where(QualityStandard.framework_id == fw.id)
        )).all()
        standards = sorted(standards, key=lambda s: (s.order_index, _order_key(s.code)))
        criteria = (await self.session.scalars(
            select(QualityCriterion).where(
                QualityCriterion.standard_id.in_([s.id for s in standards])
            )
        )).all() if standards else []
        counts = await self._coverage_counts(access, [c.id for c in criteria], department_id)
        planned = await planned_by_criterion(self.session, [c.id for c in criteria])

        by_standard: dict[UUID, list[CriterionResponse]] = defaultdict(list)
        for c in sorted(criteria, key=lambda c: (c.order_index, _order_key(c.code))):
            n = counts.get(c.id, CoverageCounts())
            by_standard[c.standard_id].append(CriterionResponse(
                id=c.id, standard_id=c.standard_id, code=c.code, title=c.title,
                guidance=c.guidance, min_evidence=c.min_evidence, order_index=c.order_index,
                coverage=coverage_status(n, c.min_evidence), counts=n,
                planned=planned.get(c.id, 0),
            ))
        standard_list = [
            StandardResponse(
                id=s.id, framework_id=s.framework_id, code=s.code, title=s.title,
                order_index=s.order_index, criteria=by_standard[s.id],
                met=sum(1 for c in by_standard[s.id] if c.coverage == "MET"),
                total=len(by_standard[s.id]),
            )
            for s in standards
        ]
        tally = defaultdict(int)
        for items in by_standard.values():
            for c in items:
                tally[c.coverage] += 1
        total = len(criteria)
        return FrameworkDetail(
            id=fw.id, code=fw.code, name=fw.name, description=fw.description,
            standards=len(standards), criteria=total,
            met=tally["MET"], partial=tally["PARTIAL"], pending=tally["PENDING"],
            expired=tally["EXPIRED"], missing=tally["MISSING"],
            readiness_pct=round(100 * tally["MET"] / total, 1) if total else 0.0,
            unplanned_gaps=sum(
                1 for items in by_standard.values() for c in items
                if c.coverage != "MET" and not c.planned
            ),
            standard_list=standard_list,
        )

    async def _coverage_counts(
        self, access: IqacAccess, criterion_ids: list[UUID], department_id: UUID | None
    ) -> dict[UUID, CoverageCounts]:
        if not criterion_ids:
            return {}
        query = (
            select(EvidenceLink.criterion_id, EvidenceDocument.status,
                   EvidenceDocument.valid_until)
            .join(EvidenceDocument, EvidenceDocument.id == EvidenceLink.document_id)
            .where(
                EvidenceLink.criterion_id.in_(criterion_ids),
                EvidenceDocument.archived_at.is_(None),
                access.visible(),
            )
        )
        if department_id is not None:
            # A department's coverage counts its own documents and institution-wide ones.
            query = query.where(or_(
                EvidenceDocument.department_id == department_id,
                EvidenceDocument.department_id.is_(None),
            ))
        today = _today()
        counts: dict[UUID, CoverageCounts] = defaultdict(CoverageCounts)
        for criterion_id, doc_status, valid_until in (await self.session.execute(query)).all():
            count_document(counts[criterion_id], doc_status, valid_until, today)
        return counts

    async def _framework(self, access: IqacAccess, framework_id: UUID) -> QualityFramework:
        fw = await self.session.get(QualityFramework, framework_id)
        if fw is None or fw.organization_id != access.org_id:
            raise NotFoundError("Framework not found")
        return fw

    async def install_bac(self, access: IqacAccess) -> FrameworkDetail:
        return await self.install_template(access, bac)

    async def install_baete(self, access: IqacAccess) -> FrameworkDetail:
        return await self.install_template(access, baete)

    async def install_template(self, access: IqacAccess, template) -> FrameworkDetail:
        """Install a built-in framework template (BAC or BAETE) for the organization, once."""
        exists = await self.session.scalar(
            select(QualityFramework.id).where(
                QualityFramework.organization_id == access.org_id,
                QualityFramework.code == template.CODE,
            )
        )
        if exists:
            raise ConflictError(f"The {template.CODE} framework is already installed")
        fw = await install_template_framework(self.session, access.org_id, template)
        write_audit_log(
            self.session, entity_type=_FRAMEWORK_ENTITY, entity_id=fw.id,
            action="IQAC_FRAMEWORK_INSTALLED", org_id=access.org_id,
            actor_user_id=access.user_id, extra={"code": template.CODE},
        )
        await self.session.commit()
        return await self.framework_detail(access, fw.id)

    async def create_framework(self, access: IqacAccess, data: FrameworkCreate) -> FrameworkDetail:
        clash = await self.session.scalar(
            select(QualityFramework.id).where(
                QualityFramework.organization_id == access.org_id,
                QualityFramework.code == data.code,
            )
        )
        if clash:
            raise ConflictError(f"A framework with code {data.code} already exists")
        fw = QualityFramework(
            organization_id=access.org_id, code=data.code, name=data.name.strip(),
            description=(data.description or "").strip() or None,
        )
        self.session.add(fw)
        await self.session.flush()
        write_audit_log(
            self.session, entity_type=_FRAMEWORK_ENTITY, entity_id=fw.id,
            action="IQAC_FRAMEWORK_CREATED", org_id=access.org_id, actor_user_id=access.user_id,
            extra={"code": fw.code},
        )
        await self.session.commit()
        return await self.framework_detail(access, fw.id)

    async def update_framework(
        self, access: IqacAccess, framework_id: UUID, data: FrameworkUpdate
    ) -> FrameworkDetail:
        fw = await self._framework(access, framework_id)
        changes = data.model_dump(exclude_unset=True)
        if "name" in changes and changes["name"]:
            fw.name = changes["name"].strip()
        if "description" in changes:
            fw.description = (changes["description"] or "").strip() or None
        write_audit_log(
            self.session, entity_type=_FRAMEWORK_ENTITY, entity_id=fw.id,
            action="IQAC_FRAMEWORK_UPDATED", org_id=access.org_id, actor_user_id=access.user_id,
            extra=changes,
        )
        await self.session.commit()
        return await self.framework_detail(access, fw.id)

    async def add_standard(
        self, access: IqacAccess, framework_id: UUID, data: StandardCreate
    ) -> FrameworkDetail:
        fw = await self._framework(access, framework_id)
        code = data.code.strip()
        await self._standard_code_free(fw.id, code)
        order = data.order_index
        if order is None:
            order = (await self.session.scalar(
                select(func.coalesce(func.max(QualityStandard.order_index), 0))
                .where(QualityStandard.framework_id == fw.id)
            )) + 1
        std = QualityStandard(
            organization_id=access.org_id, framework_id=fw.id, code=code,
            title=data.title.strip(), order_index=order,
        )
        self.session.add(std)
        await self.session.flush()
        self._framework_log(access, fw.id, "IQAC_STANDARD_ADDED", {"code": code})
        await self.session.commit()
        return await self.framework_detail(access, fw.id)

    async def update_standard(
        self, access: IqacAccess, standard_id: UUID, data: StandardUpdate
    ) -> FrameworkDetail:
        std = await self._standard(access, standard_id)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        if "code" in changes and changes["code"].strip() != std.code:
            await self._standard_code_free(std.framework_id, changes["code"].strip())
            std.code = changes["code"].strip()
        if "title" in changes:
            std.title = changes["title"].strip()
        if "order_index" in changes:
            std.order_index = changes["order_index"]
        self._framework_log(access, std.framework_id, "IQAC_STANDARD_UPDATED",
                            {"standard": std.code, **changes})
        await self.session.commit()
        return await self.framework_detail(access, std.framework_id)

    async def delete_standard(self, access: IqacAccess, standard_id: UUID) -> FrameworkDetail:
        std = await self._standard(access, standard_id)
        linked = await self.session.scalar(
            select(func.count(EvidenceLink.id))
            .join(QualityCriterion, QualityCriterion.id == EvidenceLink.criterion_id)
            .where(QualityCriterion.standard_id == std.id)
        )
        if linked:
            raise ConflictError(
                f"Standard {std.code} has evidence linked to its criteria; unlink it first"
            )
        framework_id = std.framework_id
        self._framework_log(access, framework_id, "IQAC_STANDARD_DELETED", {"code": std.code})
        await self.session.delete(std)
        await self.session.commit()
        return await self.framework_detail(access, framework_id)

    async def add_criterion(
        self, access: IqacAccess, standard_id: UUID, data: CriterionCreate
    ) -> FrameworkDetail:
        std = await self._standard(access, standard_id)
        code = data.code.strip()
        await self._criterion_code_free(std.framework_id, code)
        order = data.order_index
        if order is None:
            order = (await self.session.scalar(
                select(func.coalesce(func.max(QualityCriterion.order_index), 0))
                .where(QualityCriterion.standard_id == std.id)
            )) + 1
        self.session.add(QualityCriterion(
            organization_id=access.org_id, standard_id=std.id, code=code,
            title=data.title.strip(), guidance=(data.guidance or "").strip() or None,
            min_evidence=data.min_evidence, order_index=order,
        ))
        self._framework_log(access, std.framework_id, "IQAC_CRITERION_ADDED", {"code": code})
        await self.session.commit()
        return await self.framework_detail(access, std.framework_id)

    async def update_criterion(
        self, access: IqacAccess, criterion_id: UUID, data: CriterionUpdate
    ) -> FrameworkDetail:
        crit, std = await self._criterion(access, criterion_id)
        changes = data.model_dump(exclude_unset=True)
        if changes.get("code") and changes["code"].strip() != crit.code:
            await self._criterion_code_free(std.framework_id, changes["code"].strip())
            crit.code = changes["code"].strip()
        if changes.get("title"):
            crit.title = changes["title"].strip()
        if "guidance" in changes:
            crit.guidance = (changes["guidance"] or "").strip() or None
        if changes.get("min_evidence"):
            crit.min_evidence = changes["min_evidence"]
        if changes.get("order_index") is not None:
            crit.order_index = changes["order_index"]
        self._framework_log(access, std.framework_id, "IQAC_CRITERION_UPDATED",
                            {"criterion": crit.code, **changes})
        await self.session.commit()
        return await self.framework_detail(access, std.framework_id)

    async def delete_criterion(self, access: IqacAccess, criterion_id: UUID) -> FrameworkDetail:
        crit, std = await self._criterion(access, criterion_id)
        linked = await self.session.scalar(
            select(func.count(EvidenceLink.id)).where(EvidenceLink.criterion_id == crit.id)
        )
        if linked:
            raise ConflictError(f"Criterion {crit.code} has evidence linked to it; unlink it first")
        self._framework_log(access, std.framework_id, "IQAC_CRITERION_DELETED",
                            {"code": crit.code})
        await self.session.delete(crit)
        await self.session.commit()
        return await self.framework_detail(access, std.framework_id)

    def _framework_log(self, access: IqacAccess, framework_id: UUID, action: str, extra: dict):
        write_audit_log(
            self.session, entity_type=_FRAMEWORK_ENTITY, entity_id=framework_id, action=action,
            org_id=access.org_id, actor_user_id=access.user_id, extra=extra,
        )

    async def _standard(self, access: IqacAccess, standard_id: UUID) -> QualityStandard:
        std = await self.session.get(QualityStandard, standard_id)
        if std is None or std.organization_id != access.org_id:
            raise NotFoundError("Standard not found")
        return std

    async def _criterion(
        self, access: IqacAccess, criterion_id: UUID
    ) -> tuple[QualityCriterion, QualityStandard]:
        crit = await self.session.get(QualityCriterion, criterion_id)
        if crit is None or crit.organization_id != access.org_id:
            raise NotFoundError("Criterion not found")
        std = await self.session.get(QualityStandard, crit.standard_id)
        return crit, std

    async def _standard_code_free(self, framework_id: UUID, code: str) -> None:
        clash = await self.session.scalar(
            select(QualityStandard.id).where(
                QualityStandard.framework_id == framework_id, QualityStandard.code == code
            )
        )
        if clash:
            raise ConflictError(f"Standard {code} already exists in this framework")

    async def _criterion_code_free(self, framework_id: UUID, code: str) -> None:
        clash = await self.session.scalar(
            select(QualityCriterion.id)
            .join(QualityStandard, QualityStandard.id == QualityCriterion.standard_id)
            .where(QualityStandard.framework_id == framework_id, QualityCriterion.code == code)
        )
        if clash:
            raise ConflictError(f"Criterion {code} already exists in this framework")

    # ── Evidence: reading ────────────────────────────────────────────────────

    async def list_evidence(
        self,
        access: IqacAccess,
        *,
        status: str | None = None,
        department_id: UUID | None = None,
        criterion_id: UUID | None = None,
        document_type: str | None = None,
        expiry: str | None = None,
        q: str | None = None,
    ) -> list[EvidenceResponse]:
        query = select(EvidenceDocument).where(
            access.visible(), EvidenceDocument.archived_at.is_(None)
        )
        if status:
            query = query.where(EvidenceDocument.status == status)
        if department_id:
            query = query.where(EvidenceDocument.department_id == department_id)
        if document_type:
            query = query.where(EvidenceDocument.document_type == document_type)
        if criterion_id:
            query = query.where(EvidenceDocument.id.in_(
                select(EvidenceLink.document_id).where(EvidenceLink.criterion_id == criterion_id)
            ))
        if q and q.strip():
            like = f"%{q.strip()}%"
            query = query.where(or_(
                EvidenceDocument.title.ilike(like), EvidenceDocument.description.ilike(like)
            ))
        today = _today()
        if expiry == "EXPIRED":
            query = query.where(EvidenceDocument.valid_until < today)
        elif expiry == "EXPIRING":
            query = query.where(
                EvidenceDocument.valid_until >= today,
                EvidenceDocument.valid_until <= today + timedelta(days=EXPIRING_DAYS),
            )
        docs = (await self.session.scalars(
            query.order_by(EvidenceDocument.updated_at.desc())
        )).all()
        return await self._responses(access, list(docs))

    async def counts(self, access: IqacAccess, department_id: UUID | None = None) -> EvidenceCounts:
        query = select(EvidenceDocument.status, EvidenceDocument.valid_until).where(
            access.visible(), EvidenceDocument.archived_at.is_(None)
        )
        if department_id:
            query = query.where(EvidenceDocument.department_id == department_id)
        rows = (await self.session.execute(query)).all()
        today = _today()
        states = [expiry_state(v, today) for _, v in rows]
        return EvidenceCounts(
            total=len(rows),
            pending_review=sum(1 for s, _ in rows if s == "PENDING_REVIEW"),
            verified=sum(1 for s, _ in rows if s == "VERIFIED"),
            rejected=sum(1 for s, _ in rows if s == "REJECTED"),
            expired=states.count("EXPIRED"),
            expiring=states.count("EXPIRING"),
        )

    async def evidence_detail(self, access: IqacAccess, document_id: UUID) -> EvidenceDetail:
        doc = await self._visible_doc(access, document_id)
        [base] = await self._responses(access, [doc])
        versions = (await self.session.scalars(
            select(EvidenceVersion)
            .where(EvidenceVersion.document_id == doc.id)
            .order_by(EvidenceVersion.version_no.desc())
        )).all()
        logs = (await self.session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == _ENTITY, AuditLog.entity_id == doc.id)
            .order_by(AuditLog.created_at.desc())
        )).all()
        names = await self._user_names(
            {v.uploaded_by for v in versions} | {log.actor_user_id for log in logs}
        )
        return EvidenceDetail(
            **base.model_dump(),
            versions=[
                EvidenceVersionResponse.model_validate(v).model_copy(
                    update={"uploaded_by_name": names.get(v.uploaded_by)}
                )
                for v in versions
            ],
            history=[
                EvidenceHistoryEntry(
                    action=log.action, actor_name=names.get(log.actor_user_id),
                    before_status=log.before_status, after_status=log.after_status,
                    detail=json.loads(log.extra) if log.extra else None,
                    created_at=log.created_at,
                )
                for log in logs
            ],
        )

    async def download_link(
        self, access: IqacAccess, document_id: UUID, version_id: UUID | None = None
    ) -> DownloadLink:
        doc = await self._visible_doc(access, document_id)
        query = select(EvidenceVersion).where(EvidenceVersion.document_id == doc.id)
        if version_id:
            query = query.where(EvidenceVersion.id == version_id)
        else:
            query = query.where(EvidenceVersion.version_no == doc.current_version)
        version = await self.session.scalar(query)
        if version is None:
            raise NotFoundError("Version not found")
        url = await storage.signed_download_url(
            settings.CLOUDINARY_FOLDER_IQAC, version.storage_key
        )
        return DownloadLink(url=url, filename=version.filename)

    # ── Evidence: changing ───────────────────────────────────────────────────

    async def upload(
        self,
        access: IqacAccess,
        *,
        filename: str,
        content_type: str | None,
        body: bytes,
        title: str,
        document_type: str,
        description: str | None = None,
        department_id: UUID | None = None,
        academic_year: str | None = None,
        valid_until: date | None = None,
        criterion_ids: list[UUID] | None = None,
    ) -> EvidenceDetail:
        if not access.can_upload:
            raise ForbiddenError("You may not upload evidence")
        title = (title or "").strip()
        if not title:
            raise InvalidError("Give the document a title")
        if len(title) > 300:
            raise InvalidError("The title is longer than 300 characters")
        if document_type not in DOCUMENT_TYPES:
            raise InvalidError(f"Unknown document type {document_type}")
        department_id = await self._upload_department(access, department_id)
        criteria = await self._criteria_in_org(access, criterion_ids or [])
        ext, digest = await self._check_file(access, filename, body)

        doc = EvidenceDocument(
            id=uuid.uuid4(),
            organization_id=access.org_id, title=title,
            description=(description or "").strip() or None,
            document_type=document_type, department_id=department_id,
            owner_user_id=access.user_id, academic_year=(academic_year or "").strip() or None,
            valid_until=valid_until, status="PENDING_REVIEW", current_version=1,
        )
        self.session.add(doc)
        await self.session.flush()
        version = await self._store_version(access, doc, 1, filename, ext, content_type, body,
                                            digest, note=None)
        for crit in criteria:
            self.session.add(EvidenceLink(
                organization_id=access.org_id, document_id=doc.id, criterion_id=crit.id,
                linked_by=access.user_id,
            ))
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=doc.id, action="IQAC_EVIDENCE_UPLOADED",
            org_id=access.org_id, actor_user_id=access.user_id, after_status=doc.status,
            extra={"filename": version.filename, "criteria": [c.code for c in criteria]},
        )
        await self.session.commit()
        return await self.evidence_detail(access, doc.id)

    async def add_version(
        self,
        access: IqacAccess,
        document_id: UUID,
        *,
        filename: str,
        content_type: str | None,
        body: bytes,
        note: str | None = None,
    ) -> EvidenceDetail:
        doc = await self._editable_doc(access, document_id)
        ext, digest = await self._check_file(access, filename, body, replacing=doc.id)
        before = doc.status
        number = doc.current_version + 1
        version = await self._store_version(access, doc, number, filename, ext, content_type,
                                            body, digest, note=(note or "").strip() or None)
        doc.current_version = number
        # A new file has not been reviewed: back to the review queue.
        doc.status = "PENDING_REVIEW"
        doc.review_note = None
        doc.reviewed_by = None
        doc.reviewed_at = None
        doc.updated_at = datetime.now(UTC)
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=doc.id, action="IQAC_VERSION_UPLOADED",
            org_id=access.org_id, actor_user_id=access.user_id, before_status=before,
            after_status=doc.status, extra={"version": number, "filename": version.filename},
        )
        await self.session.commit()
        return await self.evidence_detail(access, doc.id)

    async def update(
        self, access: IqacAccess, document_id: UUID, data: EvidenceUpdate
    ) -> EvidenceDetail:
        doc = await self._editable_doc(access, document_id)
        changes = data.model_dump(exclude_unset=True)
        if "department_id" in changes and changes["department_id"] != doc.department_id:
            if not access.can_review:
                raise ForbiddenError("Only the IQAC can move a document to another department")
            if changes["department_id"] is not None:
                await self._department_in_org(access, changes["department_id"])
            doc.department_id = changes["department_id"]
        if changes.get("title"):
            doc.title = changes["title"].strip()
        if "description" in changes:
            doc.description = changes["description"]
        if changes.get("document_type"):
            doc.document_type = changes["document_type"]
        if "academic_year" in changes:
            doc.academic_year = changes["academic_year"]
        if "valid_until" in changes:
            doc.valid_until = changes["valid_until"]
        doc.updated_at = datetime.now(UTC)
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=doc.id, action="IQAC_EVIDENCE_UPDATED",
            org_id=access.org_id, actor_user_id=access.user_id, extra=changes,
        )
        await self.session.commit()
        return await self.evidence_detail(access, doc.id)

    async def set_links(
        self, access: IqacAccess, document_id: UUID, criterion_ids: list[UUID]
    ) -> EvidenceDetail:
        doc = await self._editable_doc(access, document_id)
        criteria = await self._criteria_in_org(access, criterion_ids)
        wanted = {c.id: c for c in criteria}
        current = {
            link.criterion_id: link
            for link in (await self.session.scalars(
                select(EvidenceLink).where(EvidenceLink.document_id == doc.id)
            )).all()
        }
        added = [wanted[cid] for cid in wanted if cid not in current]
        removed_ids = [cid for cid in current if cid not in wanted]
        if not added and not removed_ids:
            return await self.evidence_detail(access, doc.id)
        removed_codes = []
        if removed_ids:
            removed_codes = list((await self.session.scalars(
                select(QualityCriterion.code).where(QualityCriterion.id.in_(removed_ids))
            )).all())
        for cid in removed_ids:
            await self.session.delete(current[cid])
        for crit in added:
            self.session.add(EvidenceLink(
                organization_id=access.org_id, document_id=doc.id, criterion_id=crit.id,
                linked_by=access.user_id,
            ))
        doc.updated_at = datetime.now(UTC)
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=doc.id, action="IQAC_LINKS_CHANGED",
            org_id=access.org_id, actor_user_id=access.user_id,
            extra={"added": [c.code for c in added], "removed": removed_codes},
        )
        await self.session.commit()
        return await self.evidence_detail(access, doc.id)

    async def verify(self, access: IqacAccess, document_id: UUID, note: str | None):
        return await self._review(access, document_id, "VERIFIED", (note or "").strip() or None)

    async def reject(self, access: IqacAccess, document_id: UUID, reason: str):
        return await self._review(access, document_id, "REJECTED", reason.strip())

    async def _review(
        self, access: IqacAccess, document_id: UUID, outcome: str, note: str | None
    ) -> EvidenceDetail:
        if not access.can_review:
            raise ForbiddenError("Only the IQAC can verify or reject evidence")
        doc = await self._editable_doc(access, document_id)
        if doc.status != "PENDING_REVIEW":
            raise ConflictError("Only a document waiting for review can be verified or rejected")
        uploader = await self.session.scalar(
            select(EvidenceVersion.uploaded_by).where(
                EvidenceVersion.document_id == doc.id,
                EvidenceVersion.version_no == doc.current_version,
            )
        )
        if uploader == access.user_id and not access.may_self_review:
            raise ForbiddenError("Someone other than the uploader must review this version")
        before = doc.status
        doc.status = outcome
        doc.review_note = note
        doc.reviewed_by = access.user_id
        doc.reviewed_at = datetime.now(UTC)
        doc.updated_at = doc.reviewed_at
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=doc.id,
            action="IQAC_EVIDENCE_VERIFIED" if outcome == "VERIFIED" else "IQAC_EVIDENCE_REJECTED",
            org_id=access.org_id, actor_user_id=access.user_id, before_status=before,
            after_status=outcome,
            extra={"version": doc.current_version, **({"note": note} if note else {})},
        )
        await self.session.commit()
        return await self.evidence_detail(access, doc.id)

    async def archive(self, access: IqacAccess, document_id: UUID) -> None:
        doc = await self._editable_doc(access, document_id)
        doc.archived_at = datetime.now(UTC)
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=doc.id, action="IQAC_EVIDENCE_ARCHIVED",
            org_id=access.org_id, actor_user_id=access.user_id, before_status=doc.status,
        )
        await self.session.commit()

    # ── Helpers ──────────────────────────────────────────────────────────────

    async def _visible_doc(self, access: IqacAccess, document_id: UUID) -> EvidenceDocument:
        doc = await self.session.get(EvidenceDocument, document_id)
        if doc is None or doc.archived_at is not None or not access.can_see(doc):
            raise NotFoundError("Document not found")
        return doc

    async def _editable_doc(self, access: IqacAccess, document_id: UUID) -> EvidenceDocument:
        doc = await self._visible_doc(access, document_id)
        if not access.can_edit(doc):
            raise ForbiddenError("You may not change this document")
        return doc

    async def _upload_department(
        self, access: IqacAccess, department_id: UUID | None
    ) -> UUID | None:
        if not access.can_review:
            # Department focal persons file evidence under their own department.
            return access.department_id
        if department_id is not None:
            await self._department_in_org(access, department_id)
        return department_id

    async def _department_in_org(self, access: IqacAccess, department_id: UUID) -> None:
        dept = await self.session.get(Department, department_id)
        if dept is None or dept.organization_id != access.org_id:
            raise InvalidError("Unknown department")

    async def _criteria_in_org(
        self, access: IqacAccess, criterion_ids: list[UUID]
    ) -> list[QualityCriterion]:
        ids = list(dict.fromkeys(criterion_ids))
        if not ids:
            return []
        criteria = (await self.session.scalars(
            select(QualityCriterion).where(
                QualityCriterion.id.in_(ids), QualityCriterion.organization_id == access.org_id
            )
        )).all()
        if len(criteria) != len(ids):
            raise InvalidError("One or more criteria were not found")
        return sorted(criteria, key=lambda c: _order_key(c.code))

    async def _check_file(
        self, access: IqacAccess, filename: str, body: bytes, replacing: UUID | None = None
    ) -> tuple[str, str]:
        name = posixpath.basename((filename or "").replace("\\", "/")).strip()
        ext = posixpath.splitext(name)[1].lower()
        if not name or ext not in ALLOWED_EXTENSIONS:
            allowed = ", ".join(sorted(e.lstrip(".") for e in ALLOWED_EXTENSIONS))
            raise InvalidError(f"Upload a document file ({allowed})")
        if not body:
            raise InvalidError("The file is empty")
        if len(body) > MAX_FILE_BYTES:
            raise InvalidError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
        digest = hashlib.sha256(body).hexdigest()
        duplicate = (await self.session.execute(
            select(EvidenceDocument.id, EvidenceDocument.title)
            .join(EvidenceVersion, EvidenceVersion.document_id == EvidenceDocument.id)
            .where(
                EvidenceVersion.organization_id == access.org_id,
                EvidenceVersion.sha256 == digest,
                EvidenceDocument.archived_at.is_(None),
            )
            .limit(1)
        )).first()
        if duplicate:
            doc_id, doc_title = duplicate
            if doc_id == replacing:
                raise ConflictError("This file is already a version of this document")
            raise ConflictError(
                f'This file is already in the repository as "{doc_title}". Link that document '
                "to more criteria instead of uploading it again."
            )
        return ext, digest

    async def _store_version(
        self, access: IqacAccess, doc: EvidenceDocument, number: int, filename: str, ext: str,
        content_type: str | None, body: bytes, digest: str, note: str | None,
    ) -> EvidenceVersion:
        key = f"{access.org_id}/{doc.id}/v{number}-{uuid.uuid4().hex[:12]}{ext}"
        try:
            await storage.put_object(
                settings.CLOUDINARY_FOLDER_IQAC, key, body,
                content_type or "application/octet-stream",
            )
        except Exception as exc:  # noqa: BLE001 - any storage failure means nothing is saved
            await self.session.rollback()
            raise StorageFailedError("The file could not be stored. Try again.") from exc
        version = EvidenceVersion(
            organization_id=access.org_id, document_id=doc.id, version_no=number,
            filename=posixpath.basename(filename.replace("\\", "/")).strip()[:300],
            content_type=(content_type or "application/octet-stream")[:150],
            size_bytes=len(body), sha256=digest, storage_key=key, note=note,
            uploaded_by=access.user_id,
        )
        self.session.add(version)
        await self.session.flush()
        return version

    async def _user_names(self, ids) -> dict[UUID, str]:
        ids = {i for i in ids if i}
        if not ids:
            return {}
        rows = (await self.session.execute(
            select(User.id, User.full_name, User.email).where(User.id.in_(ids))
        )).all()
        return {uid: name or email for uid, name, email in rows}

    async def _responses(
        self, access: IqacAccess, docs: list[EvidenceDocument]
    ) -> list[EvidenceResponse]:
        if not docs:
            return []
        doc_ids = [d.id for d in docs]
        versions = {
            (v.document_id, v.version_no): v
            for v in (await self.session.scalars(
                select(EvidenceVersion).where(EvidenceVersion.document_id.in_(doc_ids))
            )).all()
        }
        link_rows = (await self.session.execute(
            select(EvidenceLink.document_id, QualityCriterion, QualityStandard.code,
                   QualityFramework.id, QualityFramework.code)
            .join(QualityCriterion, QualityCriterion.id == EvidenceLink.criterion_id)
            .join(QualityStandard, QualityStandard.id == QualityCriterion.standard_id)
            .join(QualityFramework, QualityFramework.id == QualityStandard.framework_id)
            .where(EvidenceLink.document_id.in_(doc_ids))
        )).all()
        links: dict[UUID, list[LinkedCriterion]] = defaultdict(list)
        for doc_id, crit, std_code, fw_id, fw_code in link_rows:
            links[doc_id].append(LinkedCriterion(
                id=crit.id, code=crit.code, title=crit.title, framework_id=fw_id,
                framework_code=fw_code, standard_code=std_code,
            ))
        dept_ids = {d.department_id for d in docs if d.department_id}
        departments = {}
        if dept_ids:
            departments = dict((await self.session.execute(
                select(Department.id, Department.name).where(Department.id.in_(dept_ids))
            )).all())
        names = await self._user_names(
            {d.owner_user_id for d in docs} | {d.reviewed_by for d in docs}
        )
        today = _today()
        result = []
        for d in docs:
            current = versions.get((d.id, d.current_version))
            result.append(EvidenceResponse(
                id=d.id, title=d.title, description=d.description,
                document_type=d.document_type, department_id=d.department_id,
                department_name=departments.get(d.department_id),
                owner_user_id=d.owner_user_id, owner_name=names.get(d.owner_user_id),
                academic_year=d.academic_year, valid_until=d.valid_until,
                expiry=expiry_state(d.valid_until, today), status=d.status,
                review_note=d.review_note, reviewed_by_name=names.get(d.reviewed_by),
                reviewed_at=d.reviewed_at, current_version=d.current_version,
                filename=current.filename if current else None,
                size_bytes=current.size_bytes if current else None,
                criteria=sorted(links[d.id], key=lambda c: (c.framework_code,
                                                            _order_key(c.code))),
                can_edit=access.can_edit(d),
                can_review=access.can_review and d.status == "PENDING_REVIEW",
                created_at=d.created_at, updated_at=d.updated_at,
            ))
        return result


async def install_bac_framework(session: AsyncSession, org_id: UUID) -> QualityFramework:
    """Add the BAC template's standards and criteria to an organization. Caller commits."""
    return await install_template_framework(session, org_id, bac)


async def install_template_framework(session: AsyncSession, org_id: UUID, template) -> QualityFramework:
    """Add a template's (`bac` or `baete`) standards and criteria to an organization.
    Caller commits."""
    fw = QualityFramework(
        organization_id=org_id, code=template.CODE, name=template.NAME,
        description=template.DESCRIPTION,
    )
    session.add(fw)
    await session.flush()
    for s_index, standard in enumerate(template.STANDARDS, start=1):
        std = QualityStandard(
            organization_id=org_id, framework_id=fw.id, code=standard.code,
            title=standard.title, order_index=s_index,
        )
        session.add(std)
        await session.flush()
        for c_index, criterion in enumerate(standard.criteria, start=1):
            session.add(QualityCriterion(
                organization_id=org_id, standard_id=std.id, code=criterion.code,
                title=criterion.title, guidance=criterion.guidance, order_index=c_index,
            ))
    await session.flush()
    return fw
