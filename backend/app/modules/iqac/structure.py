"""
The IQAC's view of the institution by faculty and department.

Faculties group departments; departments without a faculty are listed together under
"unassigned". Each department is read against two accreditation bodies:

- BAC (Bangladesh Accreditation Council): every program, so every department.
- BAETE (Board of Accreditation for Engineering and Technical Education): engineering
  programs only, so only departments that run one (`Program.is_engineering`).

A department's readiness for a body is the share of the body's criteria with enough
verified, current evidence, counting the department's own documents and institution-wide
ones (the same rule as the Quality Standards page). A faculty's readiness sums its
departments'. BAETE also reads each engineering program's PO attainment in the latest
term with results, using the CQI gap detector's rule: the mean across the program's
sections, attained when above the strictest curriculum PO target.
"""
from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attainment.models import POAttainmentResult
from app.modules.curriculum.models import AcademicTerm, Curriculum, SectionOffering
from app.modules.iqac import bac, baete
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.cqi_register import OPEN_ITEM
from app.modules.iqac.exceptions import NotFoundError
from app.modules.iqac.models import (
    CqiItem,
    EvidenceDocument,
    EvidenceLink,
    QualityCriterion,
    QualityFramework,
    QualityStandard,
)
from app.modules.iqac.schemas import (
    UNASSIGNED_FACULTY,
    CoverageCounts,
    DepartmentAccreditation,
    DepartmentRef,
    DepartmentSummary,
    FacultyDetail,
    FacultyRef,
    FacultySummary,
    PoAttainment,
    ProgramOutcomes,
    ProgramRef,
    Readiness,
)
from app.modules.iqac.service import IqacService, _today, count_document, coverage_status
from app.modules.obe.models import ProgramOutcome
from app.modules.org.models import Department, Faculty, Program

UNASSIGNED_NAME = "Departments without a faculty"
UNASSIGNED_SHORT = "Unassigned"
DEFAULT_PO_TARGET = 50.0


def readiness_of(met: int, total: int) -> Readiness:
    return Readiness(
        met=met, criteria=total, readiness_pct=round(100 * met / total, 1) if total else 0.0,
    )


def combine(parts: list[Readiness | None]) -> Readiness | None:
    """A faculty's readiness: its departments' met criteria over their criteria."""
    present = [p for p in parts if p is not None]
    if not present:
        return None
    return readiness_of(sum(p.met for p in present), sum(p.criteria for p in present))


class StructureService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ── Reads ─────────────────────────────────────────────────────────────────

    async def faculties(self, access: IqacAccess) -> list[FacultySummary]:
        faculties = await self._faculties(access.org_id)
        departments = await self._departments(access.org_id)
        summaries = await self._department_summaries(access, departments)
        result = [
            self._faculty_summary(f.id, f.name, f.short_name,
                                  [summaries[d.id] for d in departments if d.faculty_id == f.id])
            for f in faculties
        ]
        loose = [summaries[d.id] for d in departments if d.faculty_id is None]
        if loose:
            result.append(self._faculty_summary(
                UNASSIGNED_FACULTY, UNASSIGNED_NAME, UNASSIGNED_SHORT, loose,
            ))
        return result

    async def faculty(self, access: IqacAccess, faculty_id: str) -> FacultyDetail:
        departments = await self._departments(access.org_id)
        if faculty_id == UNASSIGNED_FACULTY:
            ref = FacultyRef(id=UNASSIGNED_FACULTY, name=UNASSIGNED_NAME,
                             short_name=UNASSIGNED_SHORT)
            description = "Departments not yet assigned to a faculty."
            members = [d for d in departments if d.faculty_id is None]
        else:
            faculty = await self._faculty(access.org_id, faculty_id)
            ref = FacultyRef(id=str(faculty.id), name=faculty.name,
                             short_name=faculty.short_name)
            description = faculty.description
            members = [d for d in departments if d.faculty_id == faculty.id]
        summaries = await self._department_summaries(access, members)
        department_list = [summaries[d.id] for d in members]
        summary = self._faculty_summary(ref.id, ref.name, ref.short_name, department_list)
        return FacultyDetail(
            **summary.model_dump(), description=description, department_list=department_list,
        )

    async def department(self, access: IqacAccess, department_id: UUID) -> DepartmentAccreditation:
        dept = await self.session.get(Department, department_id)
        if dept is None or dept.organization_id != access.org_id or dept.status != "ACTIVE":
            raise NotFoundError("Department not found")
        faculty = None
        if dept.faculty_id is not None:
            faculty = await self.session.get(Faculty, dept.faculty_id)
        faculty_ref = (
            FacultyRef(id=str(faculty.id), name=faculty.name, short_name=faculty.short_name)
            if faculty is not None and faculty.status == "ACTIVE"
            else FacultyRef(id=UNASSIGNED_FACULTY, name=UNASSIGNED_NAME,
                            short_name=UNASSIGNED_SHORT)
        )
        frameworks = await self._frameworks(access.org_id)
        engineering = [p for p in await self._programs(access.org_id, [dept.id]) if p.is_engineering]
        iqac = IqacService(self.session)
        bac_fw, baete_fw = frameworks.get(bac.CODE), frameworks.get(baete.CODE)
        return DepartmentAccreditation(
            department=DepartmentRef(id=dept.id, name=dept.name, short_name=dept.short_name),
            faculty=faculty_ref,
            bac=await iqac.framework_detail(access, bac_fw.id, dept.id) if bac_fw else None,
            baete=(
                await iqac.framework_detail(access, baete_fw.id, dept.id)
                if baete_fw and engineering else None
            ),
            programs=[await self.program_outcomes(p) for p in engineering],
        )

    async def program_outcomes(self, program: Program) -> ProgramOutcomes:
        """A program's POs with their attainment in the latest term that has PO results."""
        outcomes = await self._program_pos(program)
        term = (await self.session.execute(
            select(AcademicTerm.id, AcademicTerm.name)
            .join(SectionOffering, SectionOffering.academic_term_id == AcademicTerm.id)
            .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
            .join(POAttainmentResult, POAttainmentResult.section_offering_id == SectionOffering.id)
            .where(Curriculum.program_id == program.id)
            .order_by(AcademicTerm.start_date.desc())
            .limit(1)
        )).first()
        values: dict[str, list[Decimal]] = defaultdict(list)
        targets: dict[str, Decimal] = {}
        if term is not None:
            rows = (await self.session.execute(
                select(ProgramOutcome.code, POAttainmentResult.attainment_pct,
                       Curriculum.po_target_pct)
                .join(ProgramOutcome, ProgramOutcome.id == POAttainmentResult.program_outcome_id)
                .join(SectionOffering, SectionOffering.id == POAttainmentResult.section_offering_id)
                .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
                .where(Curriculum.program_id == program.id,
                       SectionOffering.academic_term_id == term.id)
            )).all()
            for code, pct, target in rows:
                values[code].append(Decimal(str(pct)))
                target = Decimal(str(target))
                targets[code] = max(targets.get(code, target), target)
        default_target = await self._default_target(program.id)
        return ProgramOutcomes(
            id=program.id, acronym=program.acronym, title=program.title, engineering=True,
            term=term.name if term is not None else None,
            outcomes=[
                PoAttainment(
                    code=po.code,
                    title=po.po_type or _short(po.statement),
                    attainment_pct=(
                        round(float(sum(values[po.code]) / len(values[po.code])), 1)
                        if values.get(po.code) else None
                    ),
                    target_pct=float(targets.get(po.code, default_target)),
                )
                for po in outcomes
            ],
        )

    # ── Building blocks ───────────────────────────────────────────────────────

    def _faculty_summary(self, faculty_id, name: str, short_name: str,
                         departments: list[DepartmentSummary]) -> FacultySummary:
        return FacultySummary(
            id=str(faculty_id), name=name, short_name=short_name,
            departments=len(departments),
            programs=sum(len(d.programs) for d in departments),
            engineering_programs=sum(1 for d in departments for p in d.programs if p.engineering),
            bac=combine([d.bac for d in departments]),
            baete=combine([d.baete for d in departments]),
        )

    async def _department_summaries(
        self, access: IqacAccess, departments: list[Department]
    ) -> dict[UUID, DepartmentSummary]:
        if not departments:
            return {}
        ids = [d.id for d in departments]
        programs: dict[UUID, list[Program]] = defaultdict(list)
        for p in await self._programs(access.org_id, ids):
            programs[p.department_id].append(p)
        engineering = {d for d, ps in programs.items() if any(p.is_engineering for p in ps)}

        frameworks = await self._frameworks(access.org_id)
        bac_fw, baete_fw = frameworks.get(bac.CODE), frameworks.get(baete.CODE)
        bac_ready = await self.readiness_by_department(access, bac_fw.id, ids) if bac_fw else {}
        baete_ready = (
            await self.readiness_by_department(access, baete_fw.id, [i for i in ids if i in engineering])
            if baete_fw else {}
        )
        pending = dict((await self.session.execute(
            select(EvidenceDocument.department_id, func.count(EvidenceDocument.id))
            .where(EvidenceDocument.department_id.in_(ids),
                   EvidenceDocument.status == "PENDING_REVIEW",
                   EvidenceDocument.archived_at.is_(None),
                   access.visible())
            .group_by(EvidenceDocument.department_id)
        )).all())
        open_cqi = dict((await self.session.execute(
            select(CqiItem.department_id, func.count(CqiItem.id))
            .where(CqiItem.organization_id == access.org_id, CqiItem.department_id.in_(ids),
                   CqiItem.status.in_(OPEN_ITEM))
            .group_by(CqiItem.department_id)
        )).all())
        return {
            d.id: DepartmentSummary(
                id=d.id, name=d.name, short_name=d.short_name,
                programs=[
                    ProgramRef(id=p.id, acronym=p.acronym, title=p.title,
                               engineering=p.is_engineering)
                    for p in programs[d.id]
                ],
                bac=bac_ready.get(d.id),
                baete=baete_ready.get(d.id),
                pending_documents=pending.get(d.id, 0),
                open_cqi=open_cqi.get(d.id, 0),
            )
            for d in departments
        }

    async def readiness_by_department(
        self, access: IqacAccess, framework_id: UUID, department_ids: list[UUID]
    ) -> dict[UUID, Readiness]:
        """Each department's readiness for one framework, from a single evidence query."""
        if not department_ids:
            return {}
        criteria = dict((await self.session.execute(
            select(QualityCriterion.id, QualityCriterion.min_evidence)
            .join(QualityStandard, QualityStandard.id == QualityCriterion.standard_id)
            .where(QualityStandard.framework_id == framework_id)
        )).all())
        if not criteria:
            return {d: readiness_of(0, 0) for d in department_ids}
        rows = (await self.session.execute(
            select(EvidenceLink.criterion_id, EvidenceDocument.status,
                   EvidenceDocument.valid_until, EvidenceDocument.department_id)
            .join(EvidenceDocument, EvidenceDocument.id == EvidenceLink.document_id)
            .where(EvidenceLink.criterion_id.in_(criteria),
                   EvidenceDocument.archived_at.is_(None),
                   access.visible())
        )).all()
        today = _today()
        result = {}
        for dept_id in department_ids:
            counts: dict[UUID, CoverageCounts] = defaultdict(CoverageCounts)
            for criterion_id, doc_status, valid_until, doc_dept in rows:
                # A department's coverage counts its own documents and institution-wide ones.
                if doc_dept is None or doc_dept == dept_id:
                    count_document(counts[criterion_id], doc_status, valid_until, today)
            met = sum(
                1 for cid, minimum in criteria.items()
                if coverage_status(counts.get(cid, CoverageCounts()), minimum) == "MET"
            )
            result[dept_id] = readiness_of(met, len(criteria))
        return result

    async def _frameworks(self, org_id: UUID) -> dict[str, QualityFramework]:
        rows = (await self.session.scalars(
            select(QualityFramework).where(
                QualityFramework.organization_id == org_id,
                QualityFramework.code.in_([bac.CODE, baete.CODE]),
            )
        )).all()
        return {fw.code: fw for fw in rows}

    async def _faculties(self, org_id: UUID) -> list[Faculty]:
        return list((await self.session.scalars(
            select(Faculty)
            .where(Faculty.organization_id == org_id, Faculty.status == "ACTIVE")
            .order_by(Faculty.order_index, Faculty.name)
        )).all())

    async def _faculty(self, org_id: UUID, faculty_id: str) -> Faculty:
        try:
            fid = UUID(faculty_id)
        except ValueError:
            raise NotFoundError("Faculty not found") from None
        faculty = await self.session.get(Faculty, fid)
        if faculty is None or faculty.organization_id != org_id or faculty.status != "ACTIVE":
            raise NotFoundError("Faculty not found")
        return faculty

    async def _departments(self, org_id: UUID) -> list[Department]:
        return list((await self.session.scalars(
            select(Department)
            .where(Department.organization_id == org_id, Department.status == "ACTIVE")
            .order_by(Department.name)
        )).all())

    async def _programs(self, org_id: UUID, department_ids: list[UUID]) -> list[Program]:
        return list((await self.session.scalars(
            select(Program)
            .where(Program.organization_id == org_id, Program.status == "ACTIVE",
                   Program.department_id.in_(department_ids))
            .order_by(Program.acronym)
        )).all())

    async def _program_pos(self, program: Program) -> list[ProgramOutcome]:
        own = (await self.session.scalars(
            select(ProgramOutcome)
            .where(ProgramOutcome.program_id == program.id, ProgramOutcome.status == "ACTIVE")
            .order_by(ProgramOutcome.order_index)
        )).all()
        if own or program.po_version_id is None:
            return list(own)
        return list((await self.session.scalars(
            select(ProgramOutcome)
            .where(ProgramOutcome.po_version_id == program.po_version_id,
                   ProgramOutcome.program_id.is_(None), ProgramOutcome.status == "ACTIVE")
            .order_by(ProgramOutcome.order_index)
        )).all())

    async def _default_target(self, program_id: UUID) -> float:
        target = await self.session.scalar(
            select(func.max(Curriculum.po_target_pct)).where(Curriculum.program_id == program_id)
        )
        return float(target) if target is not None else DEFAULT_PO_TARGET


def _short(statement: str, limit: int = 60) -> str:
    text = " ".join(statement.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
