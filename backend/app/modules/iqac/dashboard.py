"""The IQAC dashboard, its quality score, and the annual quality assurance report.

The quality score is an internal indicator computed from the IQAC's own records, each part
shown with its weight so anyone can see how it is made. Parts with nothing to measure yet
are left out and the remaining weights scaled up. It is not a BAC rating.
"""
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attainment.models import POAttainmentResult
from app.modules.curriculum.models import AcademicTerm, Curriculum, SectionOffering
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.cqi_register import (
    MEETING_TYPE_LABELS,
    OPEN_ITEM,
    CqiRegisterService,
    item_overdue,
    ref,
)
from app.modules.iqac.models import (
    CqiItem,
    EvidenceDocument,
    Meeting,
    PlanActivity,
    QualityFramework,
)
from app.modules.iqac.pdf import text_pdf
from app.modules.iqac.schemas import (
    AttentionItem,
    DepartmentQuality,
    FrameworkDetail,
    IqacDashboard,
    MeetingRef,
    PlanSummary,
    QualityScore,
    ScoreComponent,
    StandardReadiness,
)
from app.modules.iqac.service import IqacService
from app.modules.iqac.workplan import WorkPlanService, is_overdue
from app.modules.org.models import Department, Organization

WEIGHTS = {"evidence": 35, "plan": 20, "cqi": 15, "attainment": 15, "feedback": 15}
STALE_MEETING_DAYS = 120


def _today() -> date:
    return datetime.now(UTC).date()


def academic_year_of(day: date) -> str:
    start = day.year if day.month >= 7 else day.year - 1
    return f"{start}-{start + 1}"


def year_bounds(academic_year: str) -> tuple[date, date]:
    start = int(academic_year[:4])
    return date(start, 7, 1), date(start + 1, 6, 30)


def combine(components: list[ScoreComponent]) -> float | None:
    measured = [c for c in components if c.value is not None]
    total = sum(c.weight for c in measured)
    if not total:
        return None
    return round(sum(c.value * c.weight for c in measured) / total, 1)


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._iqac = IqacService(session)
        self._plans = WorkPlanService(session)
        self._register = CqiRegisterService(session)

    # ── Pieces ────────────────────────────────────────────────────────────────

    async def _framework(self, access: IqacAccess) -> FrameworkDetail | None:
        frameworks = (await self.session.scalars(
            select(QualityFramework).where(QualityFramework.organization_id == access.org_id)
            .order_by(QualityFramework.created_at)
        )).all()
        if not frameworks:
            return None
        main = next((f for f in frameworks if f.code == "BAC"), frameworks[0])
        return await self._iqac.framework_detail(access, main.id)

    async def _plan(self, access: IqacAccess, academic_year: str) -> PlanSummary | None:
        plans = await self._plans.list_plans(access)
        return (
            next((p for p in plans if p.academic_year == academic_year), None)
            or next((p for p in plans if p.status == "APPROVED"), None)
            or (plans[0] if plans else None)
        )

    async def _activities(self, plan_id: UUID | None) -> list[PlanActivity]:
        if plan_id is None:
            return []
        return list((await self.session.scalars(
            select(PlanActivity).where(PlanActivity.plan_id == plan_id)
        )).all())

    async def _items(self, access: IqacAccess) -> list[CqiItem]:
        return list((await self.session.scalars(
            select(CqiItem).where(CqiItem.organization_id == access.org_id)
            .order_by(CqiItem.number)
        )).all())

    async def po_attainment(self, org_id: UUID) -> tuple[str | None, int, int]:
        """(term name, program POs attained, program POs measured) in the latest term with
        PO results, using the gap detector's rule: mean above the strictest target."""
        latest = (await self.session.execute(
            select(AcademicTerm.id, AcademicTerm.name)
            .join(SectionOffering, SectionOffering.academic_term_id == AcademicTerm.id)
            .join(POAttainmentResult,
                  POAttainmentResult.section_offering_id == SectionOffering.id)
            .where(POAttainmentResult.organization_id == org_id)
            .order_by(AcademicTerm.start_date.desc())
            .limit(1)
        )).first()
        if latest is None:
            return None, 0, 0
        rows = (await self.session.execute(
            select(Curriculum.program_id, POAttainmentResult.program_outcome_id,
                   POAttainmentResult.attainment_pct, Curriculum.po_target_pct)
            .join(SectionOffering, SectionOffering.id == POAttainmentResult.section_offering_id)
            .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
            .where(POAttainmentResult.organization_id == org_id,
                   SectionOffering.academic_term_id == latest.id)
        )).all()
        values: dict[tuple, list[Decimal]] = defaultdict(list)
        targets: dict[tuple, Decimal] = {}
        for program_id, po_id, pct, target in rows:
            key = (program_id, po_id)
            values[key].append(Decimal(str(pct)))
            targets[key] = max(targets.get(key, Decimal(str(target))), Decimal(str(target)))
        attained = sum(1 for k, v in values.items() if sum(v) / len(v) > targets[k])
        return latest.name, attained, len(values)

    async def feedback(self, access: IqacAccess, academic_year: str) -> tuple[float | None, str]:
        """Mean satisfaction (0-100) from this year's surveys; filled in by the survey module."""
        from app.modules.iqac.surveys import satisfaction_for_year

        return await satisfaction_for_year(self.session, access.org_id, academic_year)

    # ── Score ─────────────────────────────────────────────────────────────────

    async def score(self, access: IqacAccess, academic_year: str, framework, plan,
                    activities, items) -> QualityScore:
        today = _today()
        parts: list[ScoreComponent] = []

        if framework and framework.criteria:
            parts.append(ScoreComponent(
                key="evidence", label="Evidence readiness", weight=WEIGHTS["evidence"],
                value=framework.readiness_pct,
                detail=f"{framework.met} of {framework.criteria} {framework.code} criteria "
                       f"met with verified, current evidence",
            ))
        else:
            parts.append(ScoreComponent(key="evidence", label="Evidence readiness",
                                        weight=WEIGHTS["evidence"], value=None,
                                        detail="No quality framework installed"))

        due = [a for a in activities if a.status != "CANCELLED" and a.due_date <= today]
        if plan and plan.status != "DRAFT" and due:
            done = sum(1 for a in due if a.status == "DONE")
            parts.append(ScoreComponent(
                key="plan", label="Work plan delivery", weight=WEIGHTS["plan"],
                value=round(100 * done / len(due), 1),
                detail=f"{done} of {len(due)} activities due so far are done",
            ))
        else:
            parts.append(ScoreComponent(
                key="plan", label="Work plan delivery", weight=WEIGHTS["plan"], value=None,
                detail="No approved plan with activities due yet" if plan is None
                or plan.status == "DRAFT" or not activities else "No activity is due yet",
            ))

        live = [i for i in items if i.status != "DROPPED"]
        if live:
            on_track = sum(
                1 for i in live
                if (i.status == "CLOSED" and i.effectiveness == "EFFECTIVE")
                or (i.status in OPEN_ITEM and not item_overdue(i, today))
            )
            parts.append(ScoreComponent(
                key="cqi", label="CQI follow-through", weight=WEIGHTS["cqi"],
                value=round(100 * on_track / len(live), 1),
                detail=f"{on_track} of {len(live)} register items closed as effective or "
                       f"on schedule",
            ))
        else:
            parts.append(ScoreComponent(key="cqi", label="CQI follow-through",
                                        weight=WEIGHTS["cqi"], value=None,
                                        detail="The CQI register is empty"))

        term, attained, measured = await self.po_attainment(access.org_id)
        parts.append(ScoreComponent(
            key="attainment", label="Program outcome attainment", weight=WEIGHTS["attainment"],
            value=round(100 * attained / measured, 1) if measured else None,
            detail=f"{attained} of {measured} program outcomes attained in {term}"
            if measured else "No published PO attainment yet",
        ))

        value, detail = await self.feedback(access, academic_year)
        parts.append(ScoreComponent(key="feedback", label="Stakeholder satisfaction",
                                    weight=WEIGHTS["feedback"], value=value, detail=detail))
        return QualityScore(value=combine(parts), components=parts)

    # ── Dashboard ─────────────────────────────────────────────────────────────

    async def dashboard(self, access: IqacAccess) -> IqacDashboard:
        today = _today()
        academic_year = academic_year_of(today)
        framework = await self._framework(access)
        plan = await self._plan(access, academic_year)
        activities = await self._activities(plan.id if plan else None)
        items = await self._items(access)
        score = await self.score(access, academic_year, framework, plan, activities, items)
        evidence = await self._iqac.counts(access)
        cqi = await self._register.counts(access)

        meetings = (await self.session.scalars(
            select(Meeting).where(Meeting.organization_id == access.org_id)
            .order_by(Meeting.held_on)
        )).all()
        held = [m for m in meetings if m.held_on <= today]
        upcoming = [m for m in meetings if m.held_on > today]
        start, end = year_bounds(academic_year)

        def mref(m):
            return MeetingRef(id=m.id, title=m.title, held_on=m.held_on, status=m.status)

        attention = self._attention(access, framework, plan, activities, items, evidence,
                                    held, today)
        return IqacDashboard(
            academic_year=academic_year,
            score=score,
            framework=framework.model_copy(update={"standard_list": []}) if framework else None,
            standards=[
                StandardReadiness(code=s.code, title=s.title, met=s.met, total=s.total)
                for s in (framework.standard_list if framework else [])
            ],
            evidence=evidence,
            plan=plan,
            cqi=cqi,
            last_meeting=mref(held[-1]) if held else None,
            next_meeting=mref(upcoming[0]) if upcoming else None,
            meetings_this_year=sum(1 for m in held if start <= m.held_on <= end),
            attention=attention,
            departments=await self._departments(access, activities, items, today),
        )

    def _attention(self, access, framework, plan, activities, items, evidence, held,
                   today) -> list[AttentionItem]:
        out: list[AttentionItem] = []
        overdue_items = [i for i in items if item_overdue(i, today)]
        if overdue_items:
            out.append(AttentionItem(
                kind="cqi_overdue", severity="high",
                title=f"{len(overdue_items)} CQI item{'s' if len(overdue_items) != 1 else ''} "
                      f"overdue",
                detail=", ".join(f"{ref(i.number)} {i.title}" for i in overdue_items[:3]),
                href="/iqac/cqi",
            ))
        for i in items:
            if i.status == "CLOSED" and i.check_verdict == "NOT_IMPROVED":
                out.append(AttentionItem(
                    kind="cqi_check", severity="high",
                    title=f"{ref(i.number)} was closed as effective, but attainment didn't "
                          f"improve",
                    detail=f"{i.title}: {float(i.check_attainment_pct)}% against a target of "
                           f"{float(i.check_target_pct)}%",
                    href="/iqac/cqi",
                ))
        overdue_acts = [a for a in activities if is_overdue(a.status, a.due_date, today)]
        if overdue_acts and plan and plan.status == "APPROVED":
            out.append(AttentionItem(
                kind="plan_overdue", severity="high",
                title=f"{len(overdue_acts)} work plan activit"
                      f"{'ies' if len(overdue_acts) != 1 else 'y'} overdue",
                detail=", ".join(a.title for a in overdue_acts[:3]),
                href="/iqac/plan",
            ))
        if evidence.expired:
            out.append(AttentionItem(
                kind="evidence_expired", severity="medium",
                title="1 verified document is past its validity date" if evidence.expired == 1
                else f"{evidence.expired} verified documents are past their validity date",
                detail="Upload a current version so the criteria count as met again.",
                href="/iqac/evidence",
            ))
        to_review = [i for i in items if i.status == "IMPLEMENTED"]
        if to_review and access.can_manage_cqi:
            checked = [i for i in to_review if i.check_verdict]
            out.append(AttentionItem(
                kind="cqi_review", severity="medium",
                title=f"{len(to_review)} CQI item{'s' if len(to_review) != 1 else ''} waiting "
                      f"for an effectiveness review",
                detail=f"{len(checked)} with an attainment check to go on" if checked else
                ", ".join(f"{ref(i.number)} {i.title}" for i in to_review[:3]),
                href="/iqac/cqi",
            ))
        if evidence.pending_review and access.can_review:
            out.append(AttentionItem(
                kind="evidence_review", severity="medium",
                title=f"{evidence.pending_review} document"
                      f"{'s' if evidence.pending_review != 1 else ''} waiting for review",
                href="/iqac/evidence",
            ))
        if framework and framework.unplanned_gaps:
            out.append(AttentionItem(
                kind="unplanned", severity="medium",
                title=f"{framework.unplanned_gaps} criteria need evidence and nobody is working "
                      f"on them",
                detail="“Plan for the gaps” on the work plan adds an activity for each.",
                href="/iqac/plan",
            ))
        if evidence.expiring:
            out.append(AttentionItem(
                kind="evidence_expiring", severity="low",
                title=f"{evidence.expiring} document{'s' if evidence.expiring != 1 else ''} "
                      f"expiring within 60 days",
                href="/iqac/evidence",
            ))
        if not held or (today - held[-1].held_on).days > STALE_MEETING_DAYS:
            out.append(AttentionItem(
                kind="meeting", severity="low",
                title="No IQAC meeting recorded" if not held else
                f"No meeting since {held[-1].held_on:%d %b %Y}",
                detail="BAC expects the IQAC committee to meet regularly (criterion 10-1).",
                href="/iqac/meetings",
            ))
        if plan is None:
            out.append(AttentionItem(kind="plan_missing", severity="medium",
                                     title="No work plan for this year", href="/iqac/plan"))
        elif plan.status == "DRAFT":
            out.append(AttentionItem(kind="plan_draft", severity="low",
                                     title=f"{plan.title} is still a draft",
                                     detail="Owners report progress once it is approved.",
                                     href="/iqac/plan"))
        return out

    async def _departments(self, access, activities, items, today) -> list[DepartmentQuality]:
        departments = (await self.session.execute(
            select(Department.id, Department.name).where(
                Department.organization_id == access.org_id)
            .order_by(Department.name)
        )).all()
        docs = (await self.session.execute(
            select(EvidenceDocument.department_id, EvidenceDocument.status,
                   func.count(EvidenceDocument.id))
            .where(EvidenceDocument.organization_id == access.org_id,
                   EvidenceDocument.archived_at.is_(None),
                   EvidenceDocument.department_id.is_not(None))
            .group_by(EvidenceDocument.department_id, EvidenceDocument.status)
        )).all()
        by_doc: dict[UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for dept_id, status, n in docs:
            by_doc[dept_id][status] += n
        out = []
        for dept_id, name in departments:
            acts = [a for a in activities if a.department_id == dept_id]
            its = [i for i in items if i.department_id == dept_id]
            row = DepartmentQuality(
                id=dept_id, name=name,
                verified_documents=by_doc[dept_id]["VERIFIED"],
                pending_documents=by_doc[dept_id]["PENDING_REVIEW"],
                open_activities=sum(1 for a in acts if a.status in ("PLANNED", "IN_PROGRESS")),
                overdue_activities=sum(1 for a in acts if is_overdue(a.status, a.due_date, today)),
                open_cqi=sum(1 for i in its if i.status in OPEN_ITEM),
                overdue_cqi=sum(1 for i in its if item_overdue(i, today)),
            )
            if any((row.verified_documents, row.pending_documents, row.open_activities,
                    row.open_cqi)):
                out.append(row)
        return out

    # ── Annual report ─────────────────────────────────────────────────────────

    async def annual_report(self, access: IqacAccess, academic_year: str) -> tuple[str, bytes]:
        """The annual quality assurance report for an academic year, as a PDF."""
        start, end = year_bounds(academic_year)
        org = await self.session.get(Organization, access.org_id)
        framework = await self._framework(access)
        plan = await self._plan(access, academic_year)
        if plan and plan.academic_year != academic_year:
            plan = None
        activities = await self._activities(plan.id if plan else None)
        items = [
            i for i in await self._items(access)
            if start <= i.created_at.date() <= end
            or (i.status in OPEN_ITEM and i.created_at.date() <= end)
            or (i.closed_at and start <= i.closed_at.date() <= end)
        ]
        score = await self.score(access, academic_year, framework, plan, activities, items)
        evidence = await self._iqac.counts(access)
        meetings = (await self.session.scalars(
            select(Meeting).where(Meeting.organization_id == access.org_id,
                                  Meeting.held_on >= start, Meeting.held_on <= end)
            .order_by(Meeting.held_on)
        )).all()
        names = await self._plans._names({a.owner_user_id for a in activities}
                                         | {i.owner_user_id for i in items})
        today = _today()

        title = f"Annual Quality Assurance Report {academic_year}"
        lines = [
            org.name if org else "",
            f"Internal Quality Assurance Cell. Covers 1 July {start.year} to 30 June {end.year}.",
            f"Generated {today:%d %B %Y} from the IQAC's records in Obelytics. Review and edit "
            f"before submission.",
            "",
            "1. SUMMARY",
            f"Quality score: {score.value if score.value is not None else 'not enough data'}"
            f" (internal indicator, not a BAC rating)",
        ]
        for c in score.components:
            value = f"{c.value:.0f}" if c.value is not None else "n/a"
            lines.append(f"  {c.label}, weight {c.weight}%: {value} ({c.detail})")

        lines += ["", "2. QUALITY STANDARDS"]
        if framework:
            lines.append(f"{framework.name}: {framework.met} of {framework.criteria} criteria met "
                         f"({framework.readiness_pct}%), {framework.partial} partial, "
                         f"{framework.pending} in review, {framework.expired} expired, "
                         f"{framework.missing} missing.")
            for s in framework.standard_list:
                lines.append(f"  Standard {s.code}. {s.title}: {s.met} of {s.total} met")
                gaps = [c for c in s.criteria if c.coverage != "MET"]
                for c in gaps:
                    lines.append(f"      {c.code} {c.title}: {c.coverage.lower()}")
        else:
            lines.append("No quality framework installed.")
        lines += ["", f"Evidence vault: {evidence.total} documents, {evidence.verified} verified, "
                      f"{evidence.pending_review} waiting for review, {evidence.rejected} "
                      f"rejected, {evidence.expired} expired."]

        lines += ["", "3. ANNUAL WORK PLAN"]
        if plan:
            c = plan.counts
            lines.append(f"{plan.title} ({plan.status.lower()}): {c.done} of "
                         f"{c.total - c.cancelled} activities done ({c.progress_pct}%), "
                         f"{c.in_progress} in progress, {c.overdue} overdue, "
                         f"{c.cancelled} cancelled.")
            for a in sorted(activities, key=lambda a: a.due_date):
                owner = names.get(a.owner_user_id, "no owner")
                late = " (overdue)" if is_overdue(a.status, a.due_date, today) else ""
                lines.append(f"  [{a.status.replace('_', ' ').lower()}{late}] {a.title}; "
                             f"{owner}; due {a.due_date:%d %b %Y}")
        else:
            lines.append(f"No work plan for {academic_year}.")

        lines += ["", "4. CONTINUOUS QUALITY IMPROVEMENT"]
        if items:
            counts = defaultdict(int)
            for i in items:
                counts[i.status] += 1
            lines.append(", ".join(f"{n} {s.lower()}" for s, n in sorted(counts.items())) + ".")
            for i in items:
                line = f"  {ref(i.number)} [{i.status.lower()}] {i.title}"
                if i.cycle > 1:
                    line += f" (cycle {i.cycle})"
                lines.append(line)
                if i.action_plan:
                    lines.append(f"      Action: {i.action_plan}")
                if i.review_note and i.status in ("CLOSED", "DROPPED"):
                    lines.append(f"      Outcome: {i.review_note}")
                if i.check_verdict:
                    lines.append(f"      Attainment check: {float(i.check_attainment_pct)}% "
                                 f"against {float(i.check_target_pct)}% "
                                 f"({i.check_verdict.replace('_', ' ').lower()})")
        else:
            lines.append("No improvement items recorded.")

        lines += ["", "5. MEETINGS"]
        if meetings:
            for m in meetings:
                decided = sum(1 for i in items if i.meeting_id == m.id)
                lines.append(f"  {m.held_on:%d %b %Y}  {m.title} "
                             f"({MEETING_TYPE_LABELS.get(m.meeting_type, 'Meeting').lower()}, "
                             f"{decided} decision{'s' if decided != 1 else ''}, minutes "
                             f"{'final' if m.status == 'FINALIZED' else 'not final'})")
        else:
            lines.append("No meetings recorded in the year.")

        from app.modules.iqac.surveys import report_lines

        lines += ["", "6. STAKEHOLDER FEEDBACK", *await report_lines(
            self.session, access.org_id, academic_year)]
        return title, text_pdf(title, lines)

    async def file_annual_report(self, access: IqacAccess, academic_year: str,
                                 criterion_ids: list[UUID]):
        from app.modules.iqac.exceptions import ForbiddenError

        if not (access.can_upload and (access.can_manage_plan or access.can_manage_cqi)):
            raise ForbiddenError("Only the IQAC files the annual report")
        title, body = await self.annual_report(access, academic_year)
        return await self._iqac.upload(
            access, filename=f"aqar-{academic_year}.pdf", content_type="application/pdf",
            body=body, title=f"{title} (generated {_today():%d %b %Y})"[:300],
            document_type="REPORT", description="Generated from the IQAC's records.",
            academic_year=academic_year, criterion_ids=criterion_ids,
        )

