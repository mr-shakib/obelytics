"""The IQAC work plan: an annual plan of activities that close the quality gaps.

A plan is DRAFT while the IQAC writes it, APPROVED once the IQAC Director signs it off
(work is reported only then), and CLOSED at the end of the year (read-only). An
activity has an owner, a department, a due date and the criteria it serves; it is DONE
only with evidence attached, and CANCELLED only with a reason. Overdue is computed: an
open activity past its due date.
"""
import json
from collections import defaultdict
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.audit.writer import write_audit_log
from app.modules.iam.models import Permission, Role, RolePermission, User, UserRoleAssignment
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.exceptions import ConflictError, ForbiddenError, InvalidError, NotFoundError
from app.modules.iqac.models import (
    ActivityCriterion,
    ActivityEvidence,
    EvidenceDocument,
    PlanActivity,
    QualityCriterion,
    QualityFramework,
    QualityStandard,
    WorkPlan,
)
from app.modules.iqac.schemas import (
    ActivityCreate,
    ActivityDetail,
    ActivityDocument,
    ActivityResponse,
    ActivityUpdate,
    EvidenceHistoryEntry,
    LinkedCriterion,
    Person,
    PlanCounts,
    PlanCreate,
    PlanDetail,
    PlanSummary,
    PlanUpdate,
    SuggestResult,
)
from app.modules.org.models import Department

OPEN = ("PLANNED", "IN_PROGRESS")
_PLAN = "iqac_plan"
_ACTIVITY = "iqac_activity"


def _today() -> date:
    return datetime.now(UTC).date()


def _order_key(code: str) -> tuple:
    return tuple(int(p) if p.isdigit() else p for p in code.replace(".", "-").split("-"))


def is_overdue(status: str, due: date, today: date | None = None) -> bool:
    return status in OPEN and due < (today or _today())


def plan_counts(activities: list[PlanActivity], today: date | None = None) -> PlanCounts:
    today = today or _today()
    counts = PlanCounts(total=len(activities))
    for a in activities:
        if a.status == "PLANNED":
            counts.planned += 1
        elif a.status == "IN_PROGRESS":
            counts.in_progress += 1
        elif a.status == "DONE":
            counts.done += 1
        else:
            counts.cancelled += 1
        if is_overdue(a.status, a.due_date, today):
            counts.overdue += 1
    live = counts.total - counts.cancelled
    counts.progress_pct = round(100 * counts.done / live, 1) if live else 0.0
    return counts


async def planned_by_criterion(
    session: AsyncSession, criterion_ids: list[UUID]
) -> dict[UUID, int]:
    """Open activities of plans that are not closed, per criterion."""
    if not criterion_ids:
        return {}
    rows = (await session.execute(
        select(ActivityCriterion.criterion_id, PlanActivity.id)
        .join(PlanActivity, PlanActivity.id == ActivityCriterion.activity_id)
        .join(WorkPlan, WorkPlan.id == PlanActivity.plan_id)
        .where(
            ActivityCriterion.criterion_id.in_(criterion_ids),
            PlanActivity.status.in_(OPEN),
            WorkPlan.status != "CLOSED",
        )
    )).all()
    counts: dict[UUID, int] = defaultdict(int)
    for criterion_id, _ in rows:
        counts[criterion_id] += 1
    return counts


class WorkPlanService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ── People who can own an activity ───────────────────────────────────────

    async def people(self, access: IqacAccess) -> list[Person]:
        """Active staff with IQAC access (any iqac.* permission, or Super Admins)."""
        rows = (await self.session.execute(
            select(User.id, User.full_name, User.email, User.department_id, Department.name)
            .outerjoin(Department, Department.id == User.department_id)
            .where(
                User.organization_id == access.org_id,
                User.status == "ACTIVE",
                User.id.in_(
                    select(UserRoleAssignment.user_id)
                    .join(Role, Role.id == UserRoleAssignment.role_id)
                    .outerjoin(RolePermission, RolePermission.role_id == Role.id)
                    .outerjoin(Permission, Permission.id == RolePermission.permission_id)
                    .where(or_(Permission.code.like("iqac.%"), Role.name == "Super Admin"))
                ),
            )
            .order_by(User.full_name)
        )).all()
        return [
            Person(id=uid, name=name or email, email=email, department_id=dept_id,
                   department_name=dept_name)
            for uid, name, email, dept_id, dept_name in rows
        ]

    # ── Plans ────────────────────────────────────────────────────────────────

    async def list_plans(self, access: IqacAccess) -> list[PlanSummary]:
        plans = (await self.session.scalars(
            select(WorkPlan).where(WorkPlan.organization_id == access.org_id)
            .order_by(WorkPlan.academic_year.desc())
        )).all()
        if not plans:
            return []
        activities = (await self.session.scalars(
            select(PlanActivity).where(PlanActivity.plan_id.in_([p.id for p in plans]))
        )).all()
        by_plan: dict[UUID, list[PlanActivity]] = defaultdict(list)
        for a in activities:
            by_plan[a.plan_id].append(a)
        names = await self._names({p.approved_by for p in plans})
        return [self._summary(p, by_plan[p.id], names) for p in plans]

    async def plan_detail(
        self,
        access: IqacAccess,
        plan_id: UUID,
        *,
        status: str | None = None,
        department_id: UUID | None = None,
        mine: bool = False,
        overdue: bool = False,
    ) -> PlanDetail:
        plan = await self._plan(access, plan_id)
        activities = list((await self.session.scalars(
            select(PlanActivity).where(PlanActivity.plan_id == plan.id)
            .order_by(PlanActivity.due_date, PlanActivity.title)
        )).all())
        names = await self._names({plan.approved_by})
        summary = self._summary(plan, activities, names)  # counts cover the whole plan
        today = _today()
        shown = [
            a for a in activities
            if (not status or a.status == status)
            and (not department_id or a.department_id == department_id)
            and (not mine or self._owns(access, a))
            and (not overdue or is_overdue(a.status, a.due_date, today))
        ]
        return PlanDetail(
            **summary.model_dump(),
            activities=await self._responses(access, plan, shown),
            can_manage=access.can_manage_plan and plan.status != "CLOSED",
            can_approve=access.can_approve_plan,
        )

    async def create_plan(self, access: IqacAccess, data: PlanCreate) -> PlanDetail:
        self._require_manager(access)
        year = data.academic_year.strip()
        clash = await self.session.scalar(select(WorkPlan.id).where(
            WorkPlan.organization_id == access.org_id, WorkPlan.academic_year == year,
        ))
        if clash:
            raise ConflictError(f"There is already a work plan for {year}")
        plan = WorkPlan(
            organization_id=access.org_id, title=data.title.strip(), academic_year=year,
            description=(data.description or "").strip() or None, status="DRAFT",
            created_by=access.user_id,
        )
        self.session.add(plan)
        await self.session.flush()
        self._log(access, _PLAN, plan.id, "IQAC_PLAN_CREATED", after="DRAFT",
                  extra={"academic_year": year})
        await self.session.commit()
        return await self.plan_detail(access, plan.id)

    async def update_plan(self, access: IqacAccess, plan_id: UUID, data: PlanUpdate) -> PlanDetail:
        self._require_manager(access)
        plan = await self._open_plan(access, plan_id)
        changes = data.model_dump(exclude_unset=True)
        if changes.get("title"):
            plan.title = changes["title"].strip()
        if "description" in changes:
            plan.description = (changes["description"] or "").strip() or None
        self._log(access, _PLAN, plan.id, "IQAC_PLAN_UPDATED", extra=changes)
        await self.session.commit()
        return await self.plan_detail(access, plan.id)

    async def approve_plan(self, access: IqacAccess, plan_id: UUID) -> PlanDetail:
        if not access.can_approve_plan:
            raise ForbiddenError("Only the IQAC Director can approve the work plan")
        plan = await self._plan(access, plan_id)
        if plan.status != "DRAFT":
            raise ConflictError("Only a draft plan can be approved")
        has_activities = await self.session.scalar(
            select(PlanActivity.id).where(PlanActivity.plan_id == plan.id).limit(1)
        )
        if not has_activities:
            raise ConflictError("Add at least one activity before approving the plan")
        plan.status = "APPROVED"
        plan.approved_by = access.user_id
        plan.approved_at = datetime.now(UTC)
        self._log(access, _PLAN, plan.id, "IQAC_PLAN_APPROVED", before="DRAFT", after="APPROVED")
        owners = (await self.session.scalars(
            select(PlanActivity.owner_user_id).where(
                PlanActivity.plan_id == plan.id, PlanActivity.owner_user_id.is_not(None),
                PlanActivity.status.in_(OPEN),
            ).distinct()
        )).all()
        for owner in owners:
            if owner != access.user_id:
                self._notify(access, owner, "IQAC_PLAN_APPROVED",
                             f"The IQAC work plan {plan.academic_year} is approved",
                             "You own activities in it. Report progress on the Work Plan page.",
                             plan.id, _PLAN)
        await self.session.commit()
        return await self.plan_detail(access, plan.id)

    async def close_plan(self, access: IqacAccess, plan_id: UUID) -> PlanDetail:
        if not access.can_approve_plan:
            raise ForbiddenError("Only the IQAC Director can close the work plan")
        plan = await self._plan(access, plan_id)
        if plan.status != "APPROVED":
            raise ConflictError("Only an approved plan can be closed")
        plan.status = "CLOSED"
        self._log(access, _PLAN, plan.id, "IQAC_PLAN_CLOSED", before="APPROVED", after="CLOSED")
        await self.session.commit()
        return await self.plan_detail(access, plan.id)

    # ── Activities ───────────────────────────────────────────────────────────

    async def add_activity(
        self, access: IqacAccess, plan_id: UUID, data: ActivityCreate
    ) -> ActivityDetail:
        self._require_manager(access)
        plan = await self._open_plan(access, plan_id)
        self._check_dates(data.start_date, data.due_date)
        await self._check_department(access, data.department_id)
        await self._check_owner(access, data.owner_user_id)
        criteria = await self._criteria(access, data.criterion_ids)
        activity = PlanActivity(
            organization_id=access.org_id, plan_id=plan.id, title=data.title.strip(),
            description=(data.description or "").strip() or None,
            department_id=data.department_id, owner_user_id=data.owner_user_id,
            start_date=data.start_date, due_date=data.due_date, status="PLANNED",
            created_by=access.user_id,
        )
        self.session.add(activity)
        await self.session.flush()
        for crit in criteria:
            self.session.add(ActivityCriterion(
                organization_id=access.org_id, activity_id=activity.id, criterion_id=crit.id,
            ))
        self._log(access, _ACTIVITY, activity.id, "IQAC_ACTIVITY_ADDED", after="PLANNED",
                  extra={"criteria": [c.code for c in criteria],
                         "due_date": data.due_date.isoformat()})
        self._notify_owner(access, plan, activity)
        await self.session.commit()
        return await self.activity_detail(access, activity.id)

    async def update_activity(
        self, access: IqacAccess, activity_id: UUID, data: ActivityUpdate
    ) -> ActivityDetail:
        self._require_manager(access)
        activity, plan = await self._activity(access, activity_id)
        self._check_plan_open(plan)
        changes = data.model_dump(exclude_unset=True)
        start = changes.get("start_date", activity.start_date)
        due = changes.get("due_date") or activity.due_date
        self._check_dates(start, due)
        if "department_id" in changes:
            await self._check_department(access, changes["department_id"])
            activity.department_id = changes["department_id"]
        owner_changed = False
        if "owner_user_id" in changes and changes["owner_user_id"] != activity.owner_user_id:
            await self._check_owner(access, changes["owner_user_id"])
            activity.owner_user_id = changes["owner_user_id"]
            owner_changed = True
        if changes.get("title"):
            activity.title = changes["title"].strip()
        if "description" in changes:
            activity.description = (changes["description"] or "").strip() or None
        activity.start_date = start
        activity.due_date = due
        log_extra = {k: v for k, v in changes.items() if k != "criterion_ids"}
        if changes.get("criterion_ids") is not None:
            log_extra["criteria"] = await self._replace_criteria(
                access, activity, changes["criterion_ids"]
            )
        activity.updated_at = datetime.now(UTC)
        self._log(access, _ACTIVITY, activity.id, "IQAC_ACTIVITY_UPDATED", extra=log_extra)
        if owner_changed:
            self._notify_owner(access, plan, activity)
        await self.session.commit()
        return await self.activity_detail(access, activity.id)

    async def delete_activity(self, access: IqacAccess, activity_id: UUID) -> None:
        self._require_manager(access)
        activity, plan = await self._activity(access, activity_id)
        if plan.status != "DRAFT":
            raise ConflictError(
                "The plan is approved: cancel the activity instead of deleting it"
            )
        self._log(access, _PLAN, plan.id, "IQAC_ACTIVITY_DELETED",
                  extra={"title": activity.title})
        await self.session.delete(activity)
        await self.session.commit()

    async def report_progress(
        self, access: IqacAccess, activity_id: UUID, new_status: str, note: str | None
    ) -> ActivityDetail:
        activity, plan = await self._activity(access, activity_id)
        self._check_plan_open(plan)
        if not self._can_update(access, activity, plan):
            raise ForbiddenError("Only the activity's owner, its department or the IQAC can "
                                 "report its progress")
        if plan.status != "APPROVED":
            raise ConflictError("Progress is reported once the plan is approved"
                                if plan.status == "DRAFT" else "The plan is closed")
        note = (note or "").strip() or None
        before = activity.status
        if before == "CANCELLED" and new_status != "CANCELLED" and not access.can_manage_plan:
            raise ForbiddenError("Only the IQAC can restore a cancelled activity")
        if new_status == "DONE":
            proof = await self.session.scalar(
                select(ActivityEvidence.id).where(ActivityEvidence.activity_id == activity.id)
                .limit(1)
            )
            if not proof:
                raise InvalidError("Attach the evidence that shows it was done first")
        if new_status == "CANCELLED" and (not note or len(note) < 5):
            raise InvalidError("Say why the activity is cancelled")
        if new_status == before and note == activity.progress_note:
            return await self.activity_detail(access, activity.id)
        activity.status = new_status
        if note is not None:
            activity.progress_note = note
        activity.completed_at = datetime.now(UTC) if new_status == "DONE" else None
        activity.updated_at = datetime.now(UTC)
        self._log(access, _ACTIVITY, activity.id, "IQAC_ACTIVITY_PROGRESS", before=before,
                  after=new_status, extra={"note": note} if note else None)
        await self.session.commit()
        return await self.activity_detail(access, activity.id)

    async def set_evidence(
        self, access: IqacAccess, activity_id: UUID, document_ids: list[UUID]
    ) -> ActivityDetail:
        activity, plan = await self._activity(access, activity_id)
        self._check_plan_open(plan)
        if not self._can_update(access, activity, plan):
            raise ForbiddenError("Only the activity's owner, its department or the IQAC can "
                                 "attach evidence")
        wanted = list(dict.fromkeys(document_ids))
        docs = []
        if wanted:
            docs = list((await self.session.scalars(
                select(EvidenceDocument).where(
                    EvidenceDocument.id.in_(wanted), EvidenceDocument.archived_at.is_(None),
                )
            )).all())
            if len(docs) != len(wanted) or not all(access.can_see(d) for d in docs):
                raise InvalidError("One or more documents were not found")
        current = {
            link.document_id: link
            for link in (await self.session.scalars(
                select(ActivityEvidence).where(ActivityEvidence.activity_id == activity.id)
            )).all()
        }
        if activity.status == "DONE" and not wanted:
            raise ConflictError("A done activity keeps its evidence; reopen it first")
        added = [d for d in docs if d.id not in current]
        removed = [doc_id for doc_id in current if doc_id not in set(wanted)]
        for doc_id in removed:
            await self.session.delete(current[doc_id])
        for doc in added:
            self.session.add(ActivityEvidence(
                organization_id=access.org_id, activity_id=activity.id, document_id=doc.id,
                attached_by=access.user_id,
            ))
        if added or removed:
            removed_titles = list((await self.session.scalars(
                select(EvidenceDocument.title).where(EvidenceDocument.id.in_(removed))
            )).all()) if removed else []
            activity.updated_at = datetime.now(UTC)
            self._log(access, _ACTIVITY, activity.id, "IQAC_ACTIVITY_EVIDENCE",
                      extra={"added": [d.title for d in added], "removed": removed_titles})
            await self.session.commit()
        return await self.activity_detail(access, activity.id)

    async def suggest_from_gaps(
        self, access: IqacAccess, plan_id: UUID, framework_id: UUID, due: date,
        gap_criteria: list[tuple[QualityCriterion, str]],
    ) -> SuggestResult:
        """One activity per criterion that isn't met and has no open activity in this plan."""
        self._require_manager(access)
        plan = await self._open_plan(access, plan_id)
        fw = await self.session.get(QualityFramework, framework_id)
        if fw is None or fw.organization_id != access.org_id:
            raise NotFoundError("Framework not found")
        covered = set((await self.session.scalars(
            select(ActivityCriterion.criterion_id)
            .join(PlanActivity, PlanActivity.id == ActivityCriterion.activity_id)
            .where(PlanActivity.plan_id == plan.id, PlanActivity.status.in_(OPEN))
        )).all())
        created = 0
        for crit, coverage in gap_criteria:
            if crit.id in covered:
                continue
            verb = "Renew the evidence" if coverage == "EXPIRED" else "Collect evidence"
            activity = PlanActivity(
                organization_id=access.org_id, plan_id=plan.id,
                title=f"{verb} for {fw.code} {crit.code}: {crit.title}"[:300],
                description=f"Typical evidence: {crit.guidance}" if crit.guidance else None,
                due_date=due, status="PLANNED", created_by=access.user_id,
            )
            self.session.add(activity)
            await self.session.flush()
            self.session.add(ActivityCriterion(
                organization_id=access.org_id, activity_id=activity.id, criterion_id=crit.id,
            ))
            created += 1
        if created:
            self._log(access, _PLAN, plan.id, "IQAC_PLAN_SUGGESTED",
                      extra={"framework": fw.code, "activities": created})
            await self.session.commit()
        return SuggestResult(created=created, plan=await self.plan_detail(access, plan.id))

    async def activity_detail(self, access: IqacAccess, activity_id: UUID) -> ActivityDetail:
        activity, plan = await self._activity(access, activity_id)
        [base] = await self._responses(access, plan, [activity])
        logs = (await self.session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == _ACTIVITY, AuditLog.entity_id == activity.id)
            .order_by(AuditLog.created_at.desc())
        )).all()
        names = await self._names({log.actor_user_id for log in logs})
        return ActivityDetail(
            **base.model_dump(),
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

    async def activities_for_criterion(
        self, access: IqacAccess, criterion_id: UUID
    ) -> list[ActivityResponse]:
        rows = (await self.session.execute(
            select(PlanActivity, WorkPlan)
            .join(WorkPlan, WorkPlan.id == PlanActivity.plan_id)
            .join(ActivityCriterion, ActivityCriterion.activity_id == PlanActivity.id)
            .where(
                ActivityCriterion.criterion_id == criterion_id,
                WorkPlan.organization_id == access.org_id,
                WorkPlan.status != "CLOSED",
            )
            .order_by(PlanActivity.due_date)
        )).all()
        result = []
        for activity, plan in rows:
            result.extend(await self._responses(access, plan, [activity]))
        return result

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _summary(self, plan: WorkPlan, activities, names) -> PlanSummary:
        return PlanSummary(
            id=plan.id, title=plan.title, academic_year=plan.academic_year,
            description=plan.description, status=plan.status,
            approved_by_name=names.get(plan.approved_by), approved_at=plan.approved_at,
            counts=plan_counts(activities), created_at=plan.created_at,
        )

    def _owns(self, access: IqacAccess, activity: PlanActivity) -> bool:
        return activity.owner_user_id == access.user_id or (
            access.can_upload and access.department_id is not None
            and activity.department_id == access.department_id
        )

    def _can_update(self, access: IqacAccess, activity: PlanActivity, plan: WorkPlan) -> bool:
        return plan.status != "CLOSED" and (access.can_manage_plan or self._owns(access, activity))

    def _require_manager(self, access: IqacAccess) -> None:
        if not access.can_manage_plan:
            raise ForbiddenError("Only the IQAC can change the work plan")

    @staticmethod
    def _check_dates(start: date | None, due: date) -> None:
        if start is not None and start > due:
            raise InvalidError("The start date is after the due date")

    @staticmethod
    def _check_plan_open(plan: WorkPlan) -> None:
        if plan.status == "CLOSED":
            raise ConflictError("The plan is closed")

    async def _plan(self, access: IqacAccess, plan_id: UUID) -> WorkPlan:
        plan = await self.session.get(WorkPlan, plan_id)
        if plan is None or plan.organization_id != access.org_id:
            raise NotFoundError("Work plan not found")
        return plan

    async def _open_plan(self, access: IqacAccess, plan_id: UUID) -> WorkPlan:
        plan = await self._plan(access, plan_id)
        self._check_plan_open(plan)
        return plan

    async def _activity(
        self, access: IqacAccess, activity_id: UUID
    ) -> tuple[PlanActivity, WorkPlan]:
        activity = await self.session.get(PlanActivity, activity_id)
        if activity is None or activity.organization_id != access.org_id:
            raise NotFoundError("Activity not found")
        return activity, await self.session.get(WorkPlan, activity.plan_id)

    async def _check_department(self, access: IqacAccess, department_id: UUID | None) -> None:
        if department_id is None:
            return
        dept = await self.session.get(Department, department_id)
        if dept is None or dept.organization_id != access.org_id:
            raise InvalidError("Unknown department")

    async def _check_owner(self, access: IqacAccess, user_id: UUID | None) -> None:
        if user_id is None:
            return
        if user_id not in {p.id for p in await self.people(access)}:
            raise InvalidError("The owner must be an active member of staff with IQAC access")

    async def _criteria(self, access: IqacAccess, ids: list[UUID]) -> list[QualityCriterion]:
        ids = list(dict.fromkeys(ids))
        if not ids:
            return []
        criteria = list((await self.session.scalars(
            select(QualityCriterion).where(
                QualityCriterion.id.in_(ids), QualityCriterion.organization_id == access.org_id,
            )
        )).all())
        if len(criteria) != len(ids):
            raise InvalidError("One or more criteria were not found")
        return sorted(criteria, key=lambda c: _order_key(c.code))

    async def _replace_criteria(
        self, access: IqacAccess, activity: PlanActivity, ids: list[UUID]
    ) -> list[str]:
        criteria = await self._criteria(access, ids)
        current = {
            link.criterion_id: link
            for link in (await self.session.scalars(
                select(ActivityCriterion).where(ActivityCriterion.activity_id == activity.id)
            )).all()
        }
        wanted = {c.id for c in criteria}
        for cid, link in current.items():
            if cid not in wanted:
                await self.session.delete(link)
        for crit in criteria:
            if crit.id not in current:
                self.session.add(ActivityCriterion(
                    organization_id=access.org_id, activity_id=activity.id, criterion_id=crit.id,
                ))
        return [c.code for c in criteria]

    async def _names(self, ids) -> dict[UUID, str]:
        ids = {i for i in ids if i}
        if not ids:
            return {}
        rows = (await self.session.execute(
            select(User.id, User.full_name, User.email).where(User.id.in_(ids))
        )).all()
        return {uid: name or email for uid, name, email in rows}

    async def _responses(
        self, access: IqacAccess, plan: WorkPlan, activities: list[PlanActivity]
    ) -> list[ActivityResponse]:
        if not activities:
            return []
        ids = [a.id for a in activities]
        crit_rows = (await self.session.execute(
            select(ActivityCriterion.activity_id, QualityCriterion, QualityStandard.code,
                   QualityFramework.id, QualityFramework.code)
            .join(QualityCriterion, QualityCriterion.id == ActivityCriterion.criterion_id)
            .join(QualityStandard, QualityStandard.id == QualityCriterion.standard_id)
            .join(QualityFramework, QualityFramework.id == QualityStandard.framework_id)
            .where(ActivityCriterion.activity_id.in_(ids))
        )).all()
        criteria: dict[UUID, list[LinkedCriterion]] = defaultdict(list)
        for activity_id, crit, std_code, fw_id, fw_code in crit_rows:
            criteria[activity_id].append(LinkedCriterion(
                id=crit.id, code=crit.code, title=crit.title, framework_id=fw_id,
                framework_code=fw_code, standard_code=std_code,
            ))
        doc_rows = (await self.session.execute(
            select(ActivityEvidence.activity_id, EvidenceDocument)
            .join(EvidenceDocument, EvidenceDocument.id == ActivityEvidence.document_id)
            .where(ActivityEvidence.activity_id.in_(ids), EvidenceDocument.archived_at.is_(None))
        )).all()
        evidence: dict[UUID, list[ActivityDocument]] = defaultdict(list)
        for activity_id, doc in doc_rows:
            if access.can_see(doc):
                evidence[activity_id].append(
                    ActivityDocument(id=doc.id, title=doc.title, status=doc.status)
                )
        dept_ids = {a.department_id for a in activities if a.department_id}
        departments = dict((await self.session.execute(
            select(Department.id, Department.name).where(Department.id.in_(dept_ids))
        )).all()) if dept_ids else {}
        names = await self._names({a.owner_user_id for a in activities})
        today = _today()
        return [
            ActivityResponse(
                id=a.id, plan_id=a.plan_id, title=a.title, description=a.description,
                department_id=a.department_id, department_name=departments.get(a.department_id),
                owner_user_id=a.owner_user_id, owner_name=names.get(a.owner_user_id),
                start_date=a.start_date, due_date=a.due_date, status=a.status,
                overdue=is_overdue(a.status, a.due_date, today), progress_note=a.progress_note,
                completed_at=a.completed_at,
                criteria=sorted(criteria[a.id], key=lambda c: (c.framework_code,
                                                               _order_key(c.code))),
                evidence=sorted(evidence[a.id], key=lambda d: d.title),
                can_update=self._can_update(access, a, plan) and plan.status == "APPROVED",
                can_edit=access.can_manage_plan and plan.status != "CLOSED",
                created_at=a.created_at, updated_at=a.updated_at,
            )
            for a in activities
        ]

    def _log(self, access: IqacAccess, entity: str, entity_id: UUID, action: str, *,
             before: str | None = None, after: str | None = None,
             extra: dict | None = None) -> None:
        write_audit_log(
            self.session, entity_type=entity, entity_id=entity_id, action=action,
            org_id=access.org_id, actor_user_id=access.user_id, before_status=before,
            after_status=after, extra=extra,
        )

    def _notify(self, access: IqacAccess, user_id: UUID, kind: str, title: str,
                body: str | None, entity_id: UUID, entity_type: str) -> None:
        from app.modules.notification.writer import write_notification

        write_notification(
            self.session, org_id=access.org_id, recipient_user_id=user_id,
            notification_type=kind, title=title[:255], body=body, entity_type=entity_type,
            entity_id=entity_id,
        )

    def _notify_owner(self, access: IqacAccess, plan: WorkPlan, activity: PlanActivity) -> None:
        if activity.owner_user_id and activity.owner_user_id != access.user_id:
            self._notify(
                access, activity.owner_user_id, "IQAC_ACTIVITY_ASSIGNED",
                f"IQAC activity assigned to you: {activity.title}",
                f"Work plan {plan.academic_year}, due {activity.due_date:%d %b %Y}.",
                activity.id, _ACTIVITY,
            )
