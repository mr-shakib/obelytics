import re
from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attainment.models import POAttainmentResult
from app.modules.audit.writer import write_audit_log
from app.modules.cqi.exceptions import GapNotFoundError, GapNotReopenableError, GapNotWaivableError
from app.modules.cqi.models import COAttainmentGap, POAttainmentGap
from app.modules.cqi.repository import COGapRepository, POGapRepository
from app.modules.cqi.schemas import (
    COAttainmentGapResponse,
    CQIFilters,
    CQISummary,
    FilterProgram,
    FilterTerm,
    GapPlanInfo,
    GapStatusCounts,
    POAttainmentGapResponse,
    POGapSection,
)
from app.modules.cqi.scope import GapScope
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    Curriculum,
    FacultyAssignment,
    Section,
    SectionOffering,
)
from app.modules.iam.models import User
from app.modules.improvement.models import ImprovementPlan
from app.modules.obe.mapping_rules import natural_key
from app.modules.obe.models import CourseOutcome, ProgramOutcome
from app.modules.org.models import Program

_WAIVABLE_STATUSES = ("OPEN", "ADDRESSED")
_UNRESOLVED = ("OPEN", "ADDRESSED")


def co_key(code: str | None) -> str:
    """CO codes as the improvement agent writes them ("co 2", "CO2") compare equal."""
    return re.sub(r"\s+", "", code or "").upper()


class CQIGapService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._co_repo = COGapRepository(session)
        self._po_repo = POGapRepository(session)

    # ── reads ─────────────────────────────────────────────────────────────────

    async def list_co_gaps(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
        status: str | None = None,
    ) -> list[COAttainmentGapResponse]:
        gaps = await self._co_repo.list_gaps(scope, program_id, academic_term_id, status)
        return await self._describe_co(gaps)

    async def list_co_gaps_for_offering(
        self, scope: GapScope, section_offering_id: UUID
    ) -> list[COAttainmentGapResponse]:
        gaps = await self._co_repo.list_by_offering(scope, section_offering_id)
        return await self._describe_co(gaps)

    async def list_po_gaps(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
        status: str | None = None,
    ) -> list[POAttainmentGapResponse]:
        gaps = await self._po_repo.list_gaps(scope, program_id, academic_term_id, status)
        return await self._describe_po(gaps)

    async def po_gap_sections(self, scope: GapScope, gap_id: UUID) -> list[POGapSection]:
        """Every section that measured the gap's PO in its program and term, weakest first."""
        gap = await self._po_repo.get(scope, gap_id)
        if gap is None:
            raise GapNotFoundError(f"No PO attainment gap {gap_id}")
        rows = (await self._session.execute(
            select(POAttainmentResult, Course.code, Course.title, Section.name, Batch.name)
            .join(SectionOffering, SectionOffering.id == POAttainmentResult.section_offering_id)
            .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
            .join(Course, Course.id == SectionOffering.course_id)
            .join(Section, Section.id == SectionOffering.section_id)
            .join(Batch, Batch.id == SectionOffering.batch_id)
            .where(
                POAttainmentResult.organization_id == gap.organization_id,
                POAttainmentResult.program_outcome_id == gap.program_outcome_id,
                Curriculum.program_id == gap.program_id,
                SectionOffering.academic_term_id == gap.academic_term_id,
            )
        )).all()
        offering_ids = [r[0].section_offering_id for r in rows]
        open_gaps: dict[UUID, int] = {}
        if offering_ids:
            open_gaps = dict((await self._session.execute(
                select(COAttainmentGap.section_offering_id, func.count())
                .where(
                    COAttainmentGap.section_offering_id.in_(offering_ids),
                    COAttainmentGap.status.in_(_UNRESOLVED),
                )
                .group_by(COAttainmentGap.section_offering_id)
            )).all())
        sections = [
            POGapSection(
                section_offering_id=result.section_offering_id,
                course_code=code,
                course_title=title,
                section_name=section,
                batch_name=batch,
                attainment_pct=result.attainment_pct,
                students_above_threshold=result.students_above_threshold,
                total_students=result.total_students,
                is_attained=result.is_attained,
                open_co_gaps=open_gaps.get(result.section_offering_id, 0),
            )
            for result, code, title, section, batch in rows
        ]
        sections.sort(key=lambda s: (
            s.attainment_pct, natural_key(s.course_code), natural_key(s.section_name)
        ))
        return sections

    async def get_summary(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
    ) -> CQISummary:
        co_counts = await self._co_repo.count_by_status(scope, program_id, academic_term_id)
        po_counts = await self._po_repo.count_by_status(scope, program_id, academic_term_id)
        return CQISummary(
            program_id=program_id,
            academic_term_id=academic_term_id,
            co_gaps=_to_counts(co_counts),
            po_gaps=_to_counts(po_counts),
        )

    async def filters(self, scope: GapScope) -> CQIFilters:
        """The programs and terms that have any gap this user may see."""
        pairs = set((await self._session.execute(
            self._co_repo.scoped(scope)
            .with_only_columns(Curriculum.program_id, SectionOffering.academic_term_id)
            .distinct()
        )).all())
        pairs |= set((await self._session.execute(
            self._po_repo.scoped(scope)
            .with_only_columns(POAttainmentGap.program_id, POAttainmentGap.academic_term_id)
            .distinct()
        )).all())
        program_ids = {p for p, _ in pairs}
        term_ids = {t for _, t in pairs}
        programs = (await self._session.execute(
            select(Program).where(Program.id.in_(program_ids))
        )).scalars().all() if program_ids else []
        terms = (await self._session.execute(
            select(AcademicTerm).where(AcademicTerm.id.in_(term_ids))
        )).scalars().all() if term_ids else []
        return CQIFilters(
            programs=sorted(
                (FilterProgram(id=p.id, acronym=p.acronym, title=p.title) for p in programs),
                key=lambda p: p.acronym,
            ),
            terms=sorted(
                (FilterTerm(id=t.id, name=t.name, start_date=t.start_date) for t in terms),
                key=lambda t: t.start_date,
                reverse=True,
            ),
            can_waive=scope.can_waive,
        )

    # ── writes ────────────────────────────────────────────────────────────────

    async def waive_co_gap(
        self, scope: GapScope, gap_id: UUID, user_id: UUID, reason: str
    ) -> COAttainmentGapResponse:
        gap = await self._co_repo.get(scope, gap_id)
        if gap is None:
            raise GapNotFoundError(f"No CO attainment gap {gap_id}")
        await self._waive(gap, "cqi_co_gap", user_id, reason)
        return (await self._describe_co([gap]))[0]

    async def waive_po_gap(
        self, scope: GapScope, gap_id: UUID, user_id: UUID, reason: str
    ) -> POAttainmentGapResponse:
        gap = await self._po_repo.get(scope, gap_id)
        if gap is None:
            raise GapNotFoundError(f"No PO attainment gap {gap_id}")
        await self._waive(gap, "cqi_po_gap", user_id, reason)
        return (await self._describe_po([gap]))[0]

    async def reopen_co_gap(
        self, scope: GapScope, gap_id: UUID, user_id: UUID
    ) -> COAttainmentGapResponse:
        gap = await self._co_repo.get(scope, gap_id)
        if gap is None:
            raise GapNotFoundError(f"No CO attainment gap {gap_id}")
        await self._reopen(gap, "cqi_co_gap", user_id)
        await sync_addressed_gaps(self._session, gap.section_offering_id)
        await self._session.commit()
        await self._session.refresh(gap)
        return (await self._describe_co([gap]))[0]

    async def reopen_po_gap(
        self, scope: GapScope, gap_id: UUID, user_id: UUID
    ) -> POAttainmentGapResponse:
        gap = await self._po_repo.get(scope, gap_id)
        if gap is None:
            raise GapNotFoundError(f"No PO attainment gap {gap_id}")
        await self._reopen(gap, "cqi_po_gap", user_id)
        await self._session.commit()
        await self._session.refresh(gap)
        return (await self._describe_po([gap]))[0]

    async def _waive(self, gap, entity_type: str, user_id: UUID, reason: str) -> None:
        if gap.status not in _WAIVABLE_STATUSES:
            raise GapNotWaivableError(
                f"Gap is {gap.status}; only OPEN or ADDRESSED gaps can be waived"
            )
        before = gap.status
        gap.status = "WAIVED"
        gap.waived_by_user_id = user_id
        gap.waiver_reason = reason
        gap.resolved_at = datetime.now(timezone.utc)
        write_audit_log(
            self._session,
            entity_type=entity_type,
            entity_id=gap.id,
            action="CQI_GAP_WAIVED",
            org_id=gap.organization_id,
            actor_user_id=user_id,
            before_status=before,
            after_status="WAIVED",
            extra={"reason": reason},
        )
        await self._session.commit()
        await self._session.refresh(gap)

    async def _reopen(self, gap, entity_type: str, user_id: UUID) -> None:
        """Undo a waiver. The next attainment computation closes the gap if it is met."""
        if gap.status != "WAIVED":
            raise GapNotReopenableError(f"Gap is {gap.status}; only a WAIVED gap can be reopened")
        write_audit_log(
            self._session,
            entity_type=entity_type,
            entity_id=gap.id,
            action="CQI_GAP_REOPENED",
            org_id=gap.organization_id,
            actor_user_id=user_id,
            before_status="WAIVED",
            after_status="OPEN",
            extra={"waiver_reason": gap.waiver_reason},
        )
        gap.status = "OPEN"
        gap.waived_by_user_id = None
        gap.waiver_reason = None
        gap.resolved_at = None
        await self._session.flush()

    # ── display ───────────────────────────────────────────────────────────────

    async def _describe_co(self, gaps: list[COAttainmentGap]) -> list[COAttainmentGapResponse]:
        if not gaps:
            return []
        offering_ids = {g.section_offering_id for g in gaps}
        offerings = {
            row[0]: row
            for row in (await self._session.execute(
                select(
                    SectionOffering.id, Course.id, Course.code, Course.title, Section.name,
                    Batch.name, AcademicTerm.id, AcademicTerm.name, AcademicTerm.start_date,
                    Program.id, Program.acronym,
                )
                .join(Course, Course.id == SectionOffering.course_id)
                .join(Section, Section.id == SectionOffering.section_id)
                .join(Batch, Batch.id == SectionOffering.batch_id)
                .join(AcademicTerm, AcademicTerm.id == SectionOffering.academic_term_id)
                .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
                .join(Program, Program.id == Curriculum.program_id)
                .where(SectionOffering.id.in_(offering_ids))
            )).all()
        }
        outcomes = {
            co_id: (code, statement)
            for co_id, code, statement in (await self._session.execute(
                select(CourseOutcome.id, CourseOutcome.code, CourseOutcome.statement)
                .where(CourseOutcome.id.in_({g.course_outcome_id for g in gaps}))
            )).all()
        }
        teachers: dict[UUID, list[str]] = defaultdict(list)
        for offering_id, name in (await self._session.execute(
            select(FacultyAssignment.section_offering_id, User.full_name)
            .join(User, User.id == FacultyAssignment.user_id)
            .where(
                FacultyAssignment.section_offering_id.in_(offering_ids),
                FacultyAssignment.role_in_course == "SECTION_TEACHER",
                FacultyAssignment.removed_at.is_(None),
            )
            .order_by(User.full_name)
        )).all():
            teachers[offering_id].append(name)
        waivers = await self._names({g.waived_by_user_id for g in gaps})
        plans: dict[UUID, tuple] = {}
        for plan in (await self._session.execute(
            select(
                ImprovementPlan.section_offering_id, ImprovementPlan.id,
                ImprovementPlan.created_at, ImprovementPlan.diagnoses, ImprovementPlan.decisions,
            )
            .where(ImprovementPlan.section_offering_id.in_(offering_ids))
            .order_by(ImprovementPlan.created_at.desc())
        )).all():
            plans.setdefault(plan[0], plan)

        described = []
        for gap in gaps:
            row = offerings.get(gap.section_offering_id)
            code, statement = outcomes.get(gap.course_outcome_id, (None, None))
            response = COAttainmentGapResponse.model_validate(gap)
            if row is not None:
                (_, course_id, course_code, course_title, section_name, batch_name, term_id,
                 term_name, _, program_id, program_acronym) = row
                response = response.model_copy(update={
                    "course_id": course_id, "course_code": course_code,
                    "course_title": course_title, "section_name": section_name,
                    "batch_name": batch_name, "academic_term_id": term_id,
                    "term_name": term_name, "program_id": program_id,
                    "program_acronym": program_acronym,
                })
            plan = plans.get(gap.section_offering_id)
            described.append(response.model_copy(update={
                "co_code": code,
                "co_statement": statement,
                "teachers": teachers.get(gap.section_offering_id, []),
                "waived_by_name": waivers.get(gap.waived_by_user_id),
                "plan": _plan_info(plan, code) if plan else None,
            }))

        def order(g: COAttainmentGapResponse):
            row = offerings.get(g.section_offering_id)
            start = row[8].toordinal() if row else 0
            return (
                -start, natural_key(g.course_code or ""), natural_key(g.section_name or ""),
                natural_key(g.co_code or ""),
            )

        described.sort(key=order)
        return described

    async def _describe_po(self, gaps: list[POAttainmentGap]) -> list[POAttainmentGapResponse]:
        if not gaps:
            return []
        programs = dict((await self._session.execute(
            select(Program.id, Program.acronym).where(Program.id.in_({g.program_id for g in gaps}))
        )).all())
        terms = {
            term_id: (name, start)
            for term_id, name, start in (await self._session.execute(
                select(AcademicTerm.id, AcademicTerm.name, AcademicTerm.start_date)
                .where(AcademicTerm.id.in_({g.academic_term_id for g in gaps}))
            )).all()
        }
        outcomes = {
            po_id: (code, statement)
            for po_id, code, statement in (await self._session.execute(
                select(ProgramOutcome.id, ProgramOutcome.code, ProgramOutcome.statement)
                .where(ProgramOutcome.id.in_({g.program_outcome_id for g in gaps}))
            )).all()
        }
        waivers = await self._names({g.waived_by_user_id for g in gaps})
        described = []
        for gap in gaps:
            code, statement = outcomes.get(gap.program_outcome_id, (None, None))
            described.append(POAttainmentGapResponse.model_validate(gap).model_copy(update={
                "program_acronym": programs.get(gap.program_id),
                "term_name": terms.get(gap.academic_term_id, (None, None))[0],
                "po_code": code,
                "po_statement": statement,
                "waived_by_name": waivers.get(gap.waived_by_user_id),
            }))

        def order(g: POAttainmentGapResponse):
            start = terms.get(g.academic_term_id, (None, None))[1]
            return (
                -(start.toordinal() if start else 0), g.program_acronym or "",
                natural_key(g.po_code or ""),
            )

        described.sort(key=order)
        return described

    async def _names(self, user_ids: set[UUID | None]) -> dict[UUID, str]:
        ids = {u for u in user_ids if u is not None}
        if not ids:
            return {}
        return dict((await self._session.execute(
            select(User.id, User.full_name).where(User.id.in_(ids))
        )).all())


def _plan_info(plan: tuple, co_code: str | None) -> GapPlanInfo:
    _, plan_id, made_at, diagnoses, decisions = plan
    decisions = decisions or {}
    interventions = [
        i
        for d in diagnoses or []
        if co_key(d.get("co")) == co_key(co_code)
        for i in d.get("interventions", [])
    ]
    return GapPlanInfo(
        plan_id=plan_id,
        made_at=made_at,
        co_interventions=len(interventions),
        co_accepted=sum(
            1 for i in interventions
            if decisions.get(i.get("id"), {}).get("decision") == "ACCEPTED"
        ),
    )


async def sync_addressed_gaps(session: AsyncSession, section_offering_id: UUID) -> None:
    """
    A CO gap is ADDRESSED while any improvement plan for its section has an accepted
    intervention for that CO, and goes back to OPEN when none does. Closed and waived
    gaps are left alone. Does not commit.
    """
    gaps = (await session.execute(
        select(COAttainmentGap, CourseOutcome.code)
        .join(CourseOutcome, CourseOutcome.id == COAttainmentGap.course_outcome_id)
        .where(
            COAttainmentGap.section_offering_id == section_offering_id,
            COAttainmentGap.status.in_(_UNRESOLVED),
        )
    )).all()
    if not gaps:
        return
    accepted: set[str] = set()
    for diagnoses, decisions in (await session.execute(
        select(ImprovementPlan.diagnoses, ImprovementPlan.decisions)
        .where(ImprovementPlan.section_offering_id == section_offering_id)
    )).all():
        decisions = decisions or {}
        for d in diagnoses or []:
            if any(
                decisions.get(i.get("id"), {}).get("decision") == "ACCEPTED"
                for i in d.get("interventions", [])
            ):
                accepted.add(co_key(d.get("co")))
    for gap, code in gaps:
        if co_key(code) in accepted:
            gap.status = "ADDRESSED"
        elif gap.status == "ADDRESSED":
            gap.status = "OPEN"
    await session.flush()


def _to_counts(counts: dict[str, int]) -> GapStatusCounts:
    return GapStatusCounts(
        open=counts.get("OPEN", 0),
        addressed=counts.get("ADDRESSED", 0),
        closed=counts.get("CLOSED", 0),
        waived=counts.get("WAIVED", 0),
    )
