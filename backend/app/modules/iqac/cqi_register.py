"""The IQAC's CQI register and its meetings.

Register items move IDENTIFIED → PLANNED (root cause and action) → IMPLEMENTED (with
evidence) → reviewed for effectiveness: an effective item is CLOSED, one that wasn't goes
back to PLANNED for another cycle. Items can be DROPPED with a reason. An item raised from
a program's PO attainment gap marks that gap ADDRESSED while the item is open.

Meetings record the agenda, attendees, minutes and decisions; each decision is a register
item (source MEETING). Finalizing a meeting locks its minutes and can file them in the
evidence vault as a PDF, linked to the criteria given.
"""
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.audit.writer import write_audit_log
from app.modules.cqi.models import POAttainmentGap
from app.modules.curriculum.models import AcademicTerm
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.effectiveness import check_item
from app.modules.iqac.exceptions import ConflictError, ForbiddenError, InvalidError, NotFoundError
from app.modules.iqac.models import (
    CqiItem,
    CqiItemCriterion,
    CqiItemEvidence,
    EvidenceDocument,
    Meeting,
    QualityCriterion,
    QualityFramework,
    QualityStandard,
)
from app.modules.iqac.pdf import text_pdf
from app.modules.iqac.schemas import (
    ActivityDocument,
    AttainmentCheck,
    Attendee,
    CqiCounts,
    CqiItemCreate,
    CqiItemDetail,
    CqiItemResponse,
    CqiItemUpdate,
    EvidenceHistoryEntry,
    GapCandidate,
    LinkedCriterion,
    MeetingCreate,
    MeetingDetail,
    MeetingSummary,
    MeetingUpdate,
    PoGapRef,
)
from app.modules.iqac.workplan import WorkPlanService
from app.modules.obe.models import ProgramOutcome
from app.modules.org.models import Department, Program

OPEN_ITEM = ("IDENTIFIED", "PLANNED", "IMPLEMENTED")
_ITEM = "iqac_cqi_item"
_MEETING = "iqac_meeting"
MEETING_TYPE_LABELS = {
    "IQAC_COMMITTEE": "IQAC committee meeting",
    "QA_REVIEW": "Quality review meeting",
    "SELF_ASSESSMENT": "Self-assessment committee meeting",
    "STAKEHOLDER": "Stakeholder consultation",
    "OTHER": "Meeting",
}


def _today() -> date:
    return datetime.now(UTC).date()


def _order_key(code: str) -> tuple:
    return tuple(int(p) if p.isdigit() else p for p in code.replace(".", "-").split("-"))


def ref(number: int) -> str:
    return f"CQI-{number:03d}"


def item_overdue(item: CqiItem, today: date | None = None) -> bool:
    return (
        item.status in ("IDENTIFIED", "PLANNED") and item.due_date is not None
        and item.due_date < (today or _today())
    )


class CqiRegisterService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._wp = WorkPlanService(session)

    # ── Reading ──────────────────────────────────────────────────────────────

    async def list_items(
        self,
        access: IqacAccess,
        *,
        status: str | None = None,
        source: str | None = None,
        department_id: UUID | None = None,
        mine: bool = False,
        overdue: bool = False,
        open_only: bool = False,
    ) -> list[CqiItemResponse]:
        query = select(CqiItem).where(CqiItem.organization_id == access.org_id)
        if status:
            query = query.where(CqiItem.status == status)
        if open_only:
            query = query.where(CqiItem.status.in_(OPEN_ITEM))
        if source:
            query = query.where(CqiItem.source == source)
        if department_id:
            query = query.where(CqiItem.department_id == department_id)
        items = list((await self.session.scalars(query.order_by(CqiItem.number.desc()))).all())
        today = _today()
        items = [
            i for i in items
            if (not mine or self._works_on(access, i))
            and (not overdue or item_overdue(i, today))
        ]
        return await self._responses(access, items)

    async def counts(self, access: IqacAccess, department_id: UUID | None = None) -> CqiCounts:
        query = select(CqiItem).where(CqiItem.organization_id == access.org_id)
        if department_id:
            query = query.where(CqiItem.department_id == department_id)
        items = (await self.session.scalars(query)).all()
        counts = CqiCounts(total=len(items))
        today = _today()
        for i in items:
            setattr(counts, i.status.lower(), getattr(counts, i.status.lower()) + 1)
            if item_overdue(i, today):
                counts.overdue += 1
            if i.status == "CLOSED" and i.effectiveness == "EFFECTIVE":
                counts.effective += 1
        counts.not_effective_reviews = await self.session.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.organization_id == access.org_id,
                AuditLog.entity_type == _ITEM,
                AuditLog.action == "IQAC_CQI_NOT_EFFECTIVE",
                *([AuditLog.entity_id.in_([i.id for i in items])] if department_id else []),
            )
        ) or 0
        return counts

    async def item_detail(self, access: IqacAccess, item_id: UUID) -> CqiItemDetail:
        item = await self._item(access, item_id)
        [base] = await self._responses(access, [item])
        logs = (await self.session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == _ITEM, AuditLog.entity_id == item.id)
            .order_by(AuditLog.created_at.desc())
        )).all()
        names = await self._wp._names({log.actor_user_id for log in logs})
        return CqiItemDetail(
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

    async def gap_candidates(self, access: IqacAccess) -> list[GapCandidate]:
        """Open PO gaps no open register item addresses yet."""
        taken = select(CqiItem.po_gap_id).where(
            CqiItem.po_gap_id.is_not(None), CqiItem.status.in_(OPEN_ITEM)
        )
        gaps = (await self.session.scalars(
            select(POAttainmentGap).where(
                POAttainmentGap.organization_id == access.org_id,
                POAttainmentGap.status.in_(("OPEN", "ADDRESSED")),
                POAttainmentGap.id.not_in(taken),
            )
        )).all()
        refs = await self._gap_refs([g.id for g in gaps])
        return [GapCandidate(**refs[g.id].model_dump()) for g in gaps if g.id in refs]

    # ── Changing items ───────────────────────────────────────────────────────

    async def raise_item(
        self, access: IqacAccess, data: CqiItemCreate, meeting: Meeting | None = None
    ) -> CqiItemDetail:
        self._require_manager(access)
        source = "MEETING" if meeting else data.source
        gap = None
        if data.po_gap_id:
            gap = await self.session.get(POAttainmentGap, data.po_gap_id)
            if gap is None or gap.organization_id != access.org_id:
                raise InvalidError("Attainment gap not found")
            source = "ATTAINMENT_GAP"
        elif source == "ATTAINMENT_GAP":
            raise InvalidError("Choose the attainment gap the item is about")
        await self._wp._check_department(access, data.department_id)
        await self._wp._check_owner(access, data.owner_user_id)
        criteria = await self._wp._criteria(access, data.criterion_ids)
        number = (await self.session.scalar(
            select(func.coalesce(func.max(CqiItem.number), 0))
            .where(CqiItem.organization_id == access.org_id)
        )) + 1
        item = CqiItem(
            organization_id=access.org_id, number=number, title=data.title.strip(),
            description=(data.description or "").strip() or None, source=source,
            po_gap_id=gap.id if gap else None, meeting_id=meeting.id if meeting else None,
            department_id=data.department_id, owner_user_id=data.owner_user_id,
            due_date=data.due_date, status="IDENTIFIED", created_by=access.user_id,
        )
        self.session.add(item)
        await self.session.flush()
        for crit in criteria:
            self.session.add(CqiItemCriterion(
                organization_id=access.org_id, item_id=item.id, criterion_id=crit.id,
            ))
        self._log(access, item, "IQAC_CQI_RAISED", after="IDENTIFIED",
                  extra={"source": source, "criteria": [c.code for c in criteria],
                         **({"meeting": meeting.title} if meeting else {})})
        if gap is not None:
            await sync_po_gap(self.session, gap.id)
        self._notify_owner(access, item)
        await self.session.commit()
        return await self.item_detail(access, item.id)

    async def update_item(
        self, access: IqacAccess, item_id: UUID, data: CqiItemUpdate
    ) -> CqiItemDetail:
        self._require_manager(access)
        item = await self._item(access, item_id)
        self._require_open(item)
        changes = data.model_dump(exclude_unset=True)
        if "department_id" in changes:
            await self._wp._check_department(access, changes["department_id"])
            item.department_id = changes["department_id"]
        owner_changed = False
        if "owner_user_id" in changes and changes["owner_user_id"] != item.owner_user_id:
            await self._wp._check_owner(access, changes["owner_user_id"])
            item.owner_user_id = changes["owner_user_id"]
            owner_changed = True
        if changes.get("title"):
            item.title = changes["title"].strip()
        if "description" in changes:
            item.description = (changes["description"] or "").strip() or None
        if "due_date" in changes:
            item.due_date = changes["due_date"]
        extra = {k: v for k, v in changes.items() if k != "criterion_ids"}
        if changes.get("criterion_ids") is not None:
            extra["criteria"] = await self._replace_criteria(access, item,
                                                             changes["criterion_ids"])
        item.updated_at = datetime.now(UTC)
        self._log(access, item, "IQAC_CQI_UPDATED", extra=extra)
        if owner_changed:
            self._notify_owner(access, item)
        await self.session.commit()
        return await self.item_detail(access, item.id)

    async def plan(
        self, access: IqacAccess, item_id: UUID, root_cause: str, action_plan: str,
        due: date | None,
    ) -> CqiItemDetail:
        item = await self._item(access, item_id)
        self._require_worker(access, item)
        if item.status not in ("IDENTIFIED", "PLANNED"):
            raise ConflictError("The action can be planned while the item is identified or "
                                "planned")
        before = item.status
        item.root_cause = root_cause.strip()
        item.action_plan = action_plan.strip()
        if due is not None:
            item.due_date = due
        if item.due_date is None:
            raise InvalidError("Set a due date for the action")
        item.status = "PLANNED"
        item.updated_at = datetime.now(UTC)
        self._log(access, item, "IQAC_CQI_PLANNED", before=before, after="PLANNED",
                  extra={"cycle": item.cycle, "due_date": item.due_date.isoformat()})
        await check_item(self.session, item)
        await self.session.commit()
        return await self.item_detail(access, item.id)

    async def implemented(self, access: IqacAccess, item_id: UUID, note: str | None):
        item = await self._item(access, item_id)
        self._require_worker(access, item)
        if item.status != "PLANNED":
            raise ConflictError("Only a planned item can be reported implemented")
        proof = await self.session.scalar(
            select(CqiItemEvidence.id).where(CqiItemEvidence.item_id == item.id).limit(1)
        )
        if not proof:
            raise InvalidError("Attach the evidence that the action was carried out first")
        item.status = "IMPLEMENTED"
        item.implementation_note = (note or "").strip() or None
        item.updated_at = datetime.now(UTC)
        self._log(access, item, "IQAC_CQI_IMPLEMENTED", before="PLANNED", after="IMPLEMENTED",
                  extra={"note": item.implementation_note} if item.implementation_note else None)
        await check_item(self.session, item)
        await self.session.commit()
        return await self.item_detail(access, item.id)

    async def review(self, access: IqacAccess, item_id: UUID, effective: bool, note: str):
        self._require_manager(access)
        item = await self._item(access, item_id)
        if item.status != "IMPLEMENTED":
            raise ConflictError("Effectiveness is reviewed once the action is implemented")
        if item.owner_user_id == access.user_id and not access.may_self_review:
            raise ForbiddenError("Someone other than the item's owner must review it")
        now = datetime.now(UTC)
        item.effectiveness = "EFFECTIVE" if effective else "NOT_EFFECTIVE"
        item.review_note = note.strip()
        item.reviewed_by = access.user_id
        item.reviewed_at = now
        item.updated_at = now
        if effective:
            item.status = "CLOSED"
            item.closed_at = now
            self._log(access, item, "IQAC_CQI_EFFECTIVE", before="IMPLEMENTED", after="CLOSED",
                      extra={"cycle": item.cycle, "note": item.review_note})
        else:
            # Another cycle: a new root cause and action are needed.
            item.status = "PLANNED"
            item.cycle += 1
            self._log(access, item, "IQAC_CQI_NOT_EFFECTIVE", before="IMPLEMENTED",
                      after="PLANNED", extra={"cycle": item.cycle - 1, "note": item.review_note})
            if item.owner_user_id and item.owner_user_id != access.user_id:
                self._wp._notify(
                    access, item.owner_user_id, "IQAC_CQI_NOT_EFFECTIVE",
                    f"{ref(item.number)} needs another action: {item.title}",
                    f"Reviewed as not effective: {item.review_note}", item.id, _ITEM,
                )
        if item.po_gap_id:
            await sync_po_gap(self.session, item.po_gap_id)
        await self.session.commit()
        return await self.item_detail(access, item.id)

    async def drop(self, access: IqacAccess, item_id: UUID, reason: str) -> CqiItemDetail:
        self._require_manager(access)
        item = await self._item(access, item_id)
        self._require_open(item)
        before = item.status
        item.status = "DROPPED"
        item.review_note = reason.strip()
        item.closed_at = datetime.now(UTC)
        item.updated_at = item.closed_at
        self._log(access, item, "IQAC_CQI_DROPPED", before=before, after="DROPPED",
                  extra={"reason": item.review_note})
        if item.po_gap_id:
            await sync_po_gap(self.session, item.po_gap_id)
        await self.session.commit()
        return await self.item_detail(access, item.id)

    async def set_evidence(
        self, access: IqacAccess, item_id: UUID, document_ids: list[UUID]
    ) -> CqiItemDetail:
        item = await self._item(access, item_id)
        self._require_worker(access, item)
        if item.status != "PLANNED":
            raise ConflictError("Evidence is attached while the action is being carried out")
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
                select(CqiItemEvidence).where(CqiItemEvidence.item_id == item.id)
            )).all()
        }
        added = [d for d in docs if d.id not in current]
        removed = [doc_id for doc_id in current if doc_id not in set(wanted)]
        for doc_id in removed:
            await self.session.delete(current[doc_id])
        for doc in added:
            self.session.add(CqiItemEvidence(
                organization_id=access.org_id, item_id=item.id, document_id=doc.id,
                attached_by=access.user_id,
            ))
        if added or removed:
            item.updated_at = datetime.now(UTC)
            self._log(access, item, "IQAC_CQI_EVIDENCE",
                      extra={"added": [d.title for d in added], "removed": len(removed)})
            await self.session.commit()
        return await self.item_detail(access, item.id)

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _works_on(self, access: IqacAccess, item: CqiItem) -> bool:
        return item.owner_user_id == access.user_id or (
            access.can_upload and access.department_id is not None
            and item.department_id == access.department_id
        )

    def _require_manager(self, access: IqacAccess) -> None:
        if not access.can_manage_cqi:
            raise ForbiddenError("Only the IQAC can do this")

    def _require_worker(self, access: IqacAccess, item: CqiItem) -> None:
        if not (access.can_manage_cqi or self._works_on(access, item)):
            raise ForbiddenError("Only the item's owner, its department or the IQAC can do this")

    @staticmethod
    def _require_open(item: CqiItem) -> None:
        if item.status not in OPEN_ITEM:
            raise ConflictError("The item is closed")

    async def _item(self, access: IqacAccess, item_id: UUID) -> CqiItem:
        item = await self.session.get(CqiItem, item_id)
        if item is None or item.organization_id != access.org_id:
            raise NotFoundError("Item not found")
        return item

    async def _replace_criteria(self, access, item: CqiItem, ids: list[UUID]) -> list[str]:
        criteria = await self._wp._criteria(access, ids)
        current = {
            link.criterion_id: link
            for link in (await self.session.scalars(
                select(CqiItemCriterion).where(CqiItemCriterion.item_id == item.id)
            )).all()
        }
        wanted = {c.id for c in criteria}
        for cid, link in current.items():
            if cid not in wanted:
                await self.session.delete(link)
        for crit in criteria:
            if crit.id not in current:
                self.session.add(CqiItemCriterion(
                    organization_id=access.org_id, item_id=item.id, criterion_id=crit.id,
                ))
        return [c.code for c in criteria]

    async def _gap_refs(self, gap_ids) -> dict[UUID, PoGapRef]:
        gap_ids = [g for g in gap_ids if g]
        if not gap_ids:
            return {}
        rows = (await self.session.execute(
            select(POAttainmentGap, Program.acronym, Program.title, AcademicTerm.name,
                   ProgramOutcome.code, ProgramOutcome.statement)
            .join(Program, Program.id == POAttainmentGap.program_id)
            .join(AcademicTerm, AcademicTerm.id == POAttainmentGap.academic_term_id)
            .join(ProgramOutcome, ProgramOutcome.id == POAttainmentGap.program_outcome_id)
            .where(POAttainmentGap.id.in_(gap_ids))
        )).all()
        return {
            gap.id: PoGapRef(
                id=gap.id, program_name=acronym or title, term_name=term, po_code=po_code,
                po_title=statement, attainment_pct=float(gap.aggregate_attainment_pct),
                threshold_pct=float(gap.threshold_pct), status=gap.status,
            )
            for gap, acronym, title, term, po_code, statement in rows
        }

    async def _responses(self, access: IqacAccess, items: list[CqiItem]) -> list[CqiItemResponse]:
        if not items:
            return []
        ids = [i.id for i in items]
        crit_rows = (await self.session.execute(
            select(CqiItemCriterion.item_id, QualityCriterion, QualityStandard.code,
                   QualityFramework.id, QualityFramework.code)
            .join(QualityCriterion, QualityCriterion.id == CqiItemCriterion.criterion_id)
            .join(QualityStandard, QualityStandard.id == QualityCriterion.standard_id)
            .join(QualityFramework, QualityFramework.id == QualityStandard.framework_id)
            .where(CqiItemCriterion.item_id.in_(ids))
        )).all()
        criteria: dict[UUID, list[LinkedCriterion]] = defaultdict(list)
        for item_id, crit, std_code, fw_id, fw_code in crit_rows:
            criteria[item_id].append(LinkedCriterion(
                id=crit.id, code=crit.code, title=crit.title, framework_id=fw_id,
                framework_code=fw_code, standard_code=std_code,
            ))
        doc_rows = (await self.session.execute(
            select(CqiItemEvidence.item_id, EvidenceDocument)
            .join(EvidenceDocument, EvidenceDocument.id == CqiItemEvidence.document_id)
            .where(CqiItemEvidence.item_id.in_(ids), EvidenceDocument.archived_at.is_(None))
        )).all()
        evidence: dict[UUID, list[ActivityDocument]] = defaultdict(list)
        for item_id, doc in doc_rows:
            if access.can_see(doc):
                evidence[item_id].append(
                    ActivityDocument(id=doc.id, title=doc.title, status=doc.status)
                )
        dept_ids = {i.department_id for i in items if i.department_id}
        departments = dict((await self.session.execute(
            select(Department.id, Department.name).where(Department.id.in_(dept_ids))
        )).all()) if dept_ids else {}
        meeting_ids = {i.meeting_id for i in items if i.meeting_id}
        meetings = dict((await self.session.execute(
            select(Meeting.id, Meeting.title).where(Meeting.id.in_(meeting_ids))
        )).all()) if meeting_ids else {}
        gaps = await self._gap_refs({i.po_gap_id for i in items})
        check_terms = {i.check_term_id for i in items if i.check_term_id}
        term_names = dict((await self.session.execute(
            select(AcademicTerm.id, AcademicTerm.name).where(AcademicTerm.id.in_(check_terms))
        )).all()) if check_terms else {}
        names = await self._wp._names(
            {i.owner_user_id for i in items} | {i.reviewed_by for i in items}
        )
        today = _today()
        return [
            CqiItemResponse(
                id=i.id, number=i.number, ref=ref(i.number), title=i.title,
                description=i.description, source=i.source, po_gap=gaps.get(i.po_gap_id),
                attainment_check=AttainmentCheck(
                    term_name=term_names.get(i.check_term_id),
                    attainment_pct=float(i.check_attainment_pct),
                    target_pct=float(i.check_target_pct),
                    baseline_pct=gaps[i.po_gap_id].attainment_pct
                    if i.po_gap_id in gaps else None,
                    verdict=i.check_verdict, checked_at=i.checked_at,
                ) if i.check_verdict and i.checked_at else None,
                meeting_id=i.meeting_id, meeting_title=meetings.get(i.meeting_id),
                department_id=i.department_id, department_name=departments.get(i.department_id),
                owner_user_id=i.owner_user_id, owner_name=names.get(i.owner_user_id),
                due_date=i.due_date, overdue=item_overdue(i, today), root_cause=i.root_cause,
                action_plan=i.action_plan, status=i.status, cycle=i.cycle,
                implementation_note=i.implementation_note, effectiveness=i.effectiveness,
                review_note=i.review_note, reviewed_by_name=names.get(i.reviewed_by),
                reviewed_at=i.reviewed_at, closed_at=i.closed_at,
                criteria=sorted(criteria[i.id], key=lambda c: (c.framework_code,
                                                               _order_key(c.code))),
                evidence=sorted(evidence[i.id], key=lambda d: d.title),
                can_work=i.status in ("IDENTIFIED", "PLANNED")
                and (access.can_manage_cqi or self._works_on(access, i)),
                can_manage=access.can_manage_cqi and i.status in OPEN_ITEM,
                created_at=i.created_at, updated_at=i.updated_at,
            )
            for i in items
        ]

    def _log(self, access: IqacAccess, item: CqiItem, action: str, *, before=None, after=None,
             extra=None) -> None:
        write_audit_log(
            self.session, entity_type=_ITEM, entity_id=item.id, action=action,
            org_id=access.org_id, actor_user_id=access.user_id, before_status=before,
            after_status=after, extra=extra,
        )

    def _notify_owner(self, access: IqacAccess, item: CqiItem) -> None:
        if item.owner_user_id and item.owner_user_id != access.user_id:
            self._wp._notify(
                access, item.owner_user_id, "IQAC_CQI_ASSIGNED",
                f"{ref(item.number)} assigned to you: {item.title}",
                "Find the root cause, plan the action and attach the evidence when it is done.",
                item.id, _ITEM,
            )


async def sync_po_gap(session: AsyncSession, gap_id: UUID) -> None:
    """A PO gap is ADDRESSED while an open register item is about it; OPEN otherwise.

    Closed and waived gaps are left alone. Does not commit.
    """
    gap = await session.get(POAttainmentGap, gap_id)
    if gap is None or gap.status not in ("OPEN", "ADDRESSED"):
        return
    await session.flush()
    open_item = await session.scalar(
        select(CqiItem.id).where(CqiItem.po_gap_id == gap_id, CqiItem.status.in_(OPEN_ITEM))
        .limit(1)
    )
    gap.status = "ADDRESSED" if open_item else "OPEN"


class MeetingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._wp = WorkPlanService(session)
        self._register = CqiRegisterService(session)

    async def list_meetings(self, access: IqacAccess) -> list[MeetingSummary]:
        meetings = [
            m for m in (await self.session.scalars(
                select(Meeting).where(Meeting.organization_id == access.org_id)
                .order_by(Meeting.held_on.desc())
            )).all()
            if self._can_see(access, m)
        ]
        decisions = await self._decision_counts([m.id for m in meetings])
        return [self._summary(m, decisions.get(m.id, (0, 0))) for m in meetings]

    async def detail(self, access: IqacAccess, meeting_id: UUID) -> MeetingDetail:
        meeting = await self._meeting(access, meeting_id)
        items = list((await self.session.scalars(
            select(CqiItem).where(CqiItem.meeting_id == meeting.id).order_by(CqiItem.number)
        )).all())
        attendee_ids = [UUID(str(u)) for u in meeting.attendee_user_ids or []]
        names = await self._wp._names(set(attendee_ids) | {meeting.finalized_by})
        decisions = await self._decision_counts([meeting.id])
        return MeetingDetail(
            **self._summary(meeting, decisions.get(meeting.id, (0, 0))).model_dump(),
            agenda=meeting.agenda, minutes=meeting.minutes,
            attendee_list=[Attendee(id=u, name=names.get(u, "Unknown")) for u in attendee_ids],
            guests=meeting.guests, minutes_document_id=meeting.minutes_document_id,
            finalized_by_name=names.get(meeting.finalized_by), finalized_at=meeting.finalized_at,
            decision_items=await self._register._responses(access, items),
            can_manage=access.can_manage_cqi and meeting.status == "SCHEDULED",
        )

    async def create(self, access: IqacAccess, data: MeetingCreate) -> MeetingDetail:
        self._register._require_manager(access)
        attendees = await self._attendees(access, data.attendee_user_ids)
        meeting = Meeting(
            organization_id=access.org_id, title=data.title.strip(),
            meeting_type=data.meeting_type, held_on=data.held_on,
            location=(data.location or "").strip() or None,
            agenda=(data.agenda or "").strip() or None,
            attendee_user_ids=[str(u) for u in attendees],
            guests=(data.guests or "").strip() or None, status="SCHEDULED",
            created_by=access.user_id,
        )
        self.session.add(meeting)
        await self.session.flush()
        self._log(access, meeting, "IQAC_MEETING_SCHEDULED",
                  extra={"held_on": data.held_on.isoformat()})
        await self.session.commit()
        return await self.detail(access, meeting.id)

    async def update(self, access: IqacAccess, meeting_id: UUID, data: MeetingUpdate):
        self._register._require_manager(access)
        meeting = await self._open_meeting(access, meeting_id)
        changes = data.model_dump(exclude_unset=True)
        if changes.get("attendee_user_ids") is not None:
            attendees = await self._attendees(access, changes["attendee_user_ids"])
            meeting.attendee_user_ids = [str(u) for u in attendees]
        for field in ("title", "meeting_type", "held_on"):
            if changes.get(field):
                setattr(meeting, field, changes[field].strip()
                        if isinstance(changes[field], str) else changes[field])
        for field in ("location", "agenda", "minutes", "guests"):
            if field in changes:
                setattr(meeting, field, (changes[field] or "").strip() or None)
        meeting.updated_at = datetime.now(UTC)
        await self.session.commit()
        return await self.detail(access, meeting.id)

    async def add_decision(self, access: IqacAccess, meeting_id: UUID, data: CqiItemCreate):
        meeting = await self._open_meeting(access, meeting_id)
        data = data.model_copy(update={"source": "MEETING", "po_gap_id": None})
        await self._register.raise_item(access, data, meeting=meeting)
        return await self.detail(access, meeting.id)

    async def finalize(
        self, access: IqacAccess, meeting_id: UUID, file_as_evidence: bool,
        criterion_ids: list[UUID],
    ) -> MeetingDetail:
        from app.modules.iqac.service import IqacService

        self._register._require_manager(access)
        meeting = await self._open_meeting(access, meeting_id)
        if not (meeting.minutes or "").strip():
            raise InvalidError("Write the minutes before finalizing the meeting")
        # A day of slack: held_on is the organizer's local date, ahead of UTC east of Greenwich.
        if meeting.held_on > _today() + timedelta(days=1):
            raise ConflictError("A meeting can be finalized once it has been held")
        if file_as_evidence and not access.can_upload:
            raise ForbiddenError("You may not upload evidence")
        document_id = None
        if file_as_evidence:
            detail = await IqacService(self.session).upload(
                access, filename=f"minutes-{meeting.held_on.isoformat()}.pdf",
                content_type="application/pdf", body=await self._minutes_pdf(meeting),
                title=f"Minutes: {meeting.title} ({meeting.held_on:%d %b %Y})"[:300],
                document_type="MINUTES",
                description="Minutes filed from the IQAC meeting record.",
                academic_year=None, criterion_ids=criterion_ids,
            )
            document_id = detail.id
        meeting = await self.session.get(Meeting, meeting_id)
        meeting.status = "FINALIZED"
        meeting.minutes_document_id = document_id
        meeting.finalized_by = access.user_id
        meeting.finalized_at = datetime.now(UTC)
        self._log(access, meeting, "IQAC_MEETING_FINALIZED",
                  extra={"filed_as_evidence": bool(document_id)})
        await self.session.commit()
        return await self.detail(access, meeting.id)

    async def _minutes_pdf(self, meeting: Meeting) -> bytes:
        attendee_ids = [UUID(str(u)) for u in meeting.attendee_user_ids or []]
        names = await self._wp._names(set(attendee_ids))
        items = (await self.session.scalars(
            select(CqiItem).where(CqiItem.meeting_id == meeting.id).order_by(CqiItem.number)
        )).all()
        owners = await self._wp._names({i.owner_user_id for i in items})
        lines = [
            f"{MEETING_TYPE_LABELS.get(meeting.meeting_type, 'Meeting')}, "
            f"{meeting.held_on:%d %B %Y}" + (f", {meeting.location}" if meeting.location else ""),
            "",
            "Present: " + (", ".join(sorted(names.get(u, "Unknown") for u in attendee_ids))
                           or "not recorded"),
        ]
        if meeting.guests:
            lines.append(f"Also present: {meeting.guests}")
        if meeting.agenda:
            lines += ["", "AGENDA", *meeting.agenda.splitlines()]
        lines += ["", "MINUTES", *(meeting.minutes or "").splitlines()]
        if items:
            lines += ["", "DECISIONS AND ACTIONS"]
            for i in items:
                who = owners.get(i.owner_user_id, "owner to be named")
                due = f", due {i.due_date:%d %b %Y}" if i.due_date else ""
                lines.append(f"  {ref(i.number)}  {i.title} ({who}{due})")
        return text_pdf(meeting.title, lines)

    def _can_see(self, access: IqacAccess, meeting: Meeting) -> bool:
        return (
            access.can_manage_cqi or meeting.status == "FINALIZED"
            or str(access.user_id) in (meeting.attendee_user_ids or [])
        )

    async def _meeting(self, access: IqacAccess, meeting_id: UUID) -> Meeting:
        meeting = await self.session.get(Meeting, meeting_id)
        if (meeting is None or meeting.organization_id != access.org_id
                or not self._can_see(access, meeting)):
            raise NotFoundError("Meeting not found")
        return meeting

    async def _open_meeting(self, access: IqacAccess, meeting_id: UUID) -> Meeting:
        meeting = await self._meeting(access, meeting_id)
        if meeting.status != "SCHEDULED":
            raise ConflictError("The meeting's minutes are final")
        return meeting

    async def _attendees(self, access: IqacAccess, ids: list[UUID]) -> list[UUID]:
        ids = list(dict.fromkeys(ids))
        if not ids:
            return []
        from app.modules.iam.models import User

        found = set((await self.session.scalars(
            select(User.id).where(User.id.in_(ids), User.organization_id == access.org_id)
        )).all())
        if len(found) != len(ids):
            raise InvalidError("One or more attendees were not found")
        return ids

    async def _decision_counts(self, meeting_ids) -> dict[UUID, tuple[int, int]]:
        if not meeting_ids:
            return {}
        rows = (await self.session.execute(
            select(CqiItem.meeting_id, CqiItem.status).where(CqiItem.meeting_id.in_(meeting_ids))
        )).all()
        counts: dict[UUID, list[int]] = defaultdict(lambda: [0, 0])
        for meeting_id, status in rows:
            counts[meeting_id][0] += 1
            if status in OPEN_ITEM:
                counts[meeting_id][1] += 1
        return {k: (v[0], v[1]) for k, v in counts.items()}

    @staticmethod
    def _summary(meeting: Meeting, decisions: tuple[int, int]) -> MeetingSummary:
        return MeetingSummary(
            id=meeting.id, title=meeting.title, meeting_type=meeting.meeting_type,
            held_on=meeting.held_on, location=meeting.location, status=meeting.status,
            attendees=len(meeting.attendee_user_ids or []), decisions=decisions[0],
            open_decisions=decisions[1],
        )

    def _log(self, access: IqacAccess, meeting: Meeting, action: str, extra=None) -> None:
        write_audit_log(
            self.session, entity_type=_MEETING, entity_id=meeting.id, action=action,
            org_id=access.org_id, actor_user_id=access.user_id, extra=extra,
        )
