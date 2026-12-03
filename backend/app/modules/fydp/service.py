"""
FYDP workflow: groups, checkpoint attempts, gates and decisions, marks, deliverables,
supervision meetings, readiness checks and boards.

Who may do what
  - fydp.manage (FYDP Committee, Program Coordinator, Super Admin): everything,
    including entering marks on an evaluator's behalf.
  - fydp.read: see every group in the programs the user is scoped to.
  - Otherwise a user sees the groups they supervise and the groups on boards they
    sit on. A supervisor enters supervisor marks, logs follow-ups, reviews
    deliverables and recommends the group to a board. A board member enters the
    examiner marks; in an externally examined phase only the external examiner does.
  - A student sees their own group and submits deliverable links.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import ResultPublication, Student, StudentEnrollment
from app.modules.audit.writer import write_audit_log
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    Curriculum,
    CurriculumCourseSlot,
    Section,
    SectionOffering,
)
from app.modules.fydp import gates
from app.modules.fydp import schemas as s
from app.modules.fydp.exceptions import (
    FYDPConflictError,
    FYDPForbiddenError,
    FYDPInvalidError,
    FYDPNotFoundError,
)
from app.modules.fydp.guidebook import (
    EVALUATOR_ROLES,
    GUIDEBOOK_V2_1,
    GUIDEBOOK_V2_1_EFFECTIVE,
    GUIDEBOOK_V2_1_TITLE,
    GUIDEBOOK_V2_1_VERSION,
    PolicyRules,
)
from app.modules.fydp.models import (
    FYDPAttempt,
    FYDPBoard,
    FYDPBoardMember,
    FYDPDeliverable,
    FYDPGroup,
    FYDPGroupMember,
    FYDPMark,
    FYDPPolicy,
    FYDPReadinessCheck,
    FYDPResearchOutput,
    FYDPSupervisionMeeting,
)
from app.modules.iam.models import User
from app.modules.notification.writer import write_notification
from app.modules.obe.models import CourseOutcome
from app.modules.org.models import Program

_ZERO = Decimal("0")


@dataclass
class Actor:
    user_id: UUID
    org_id: UUID
    is_super_admin: bool
    permissions: frozenset[str]
    # None = not restricted to particular programs
    program_ids: list[UUID] | None

    @property
    def can_manage(self) -> bool:
        return self.is_super_admin or "fydp.manage" in self.permissions

    @property
    def can_read_all(self) -> bool:
        return self.can_manage or "fydp.read" in self.permissions

    def in_scope(self, program_id: UUID) -> bool:
        return self.program_ids is None or program_id in self.program_ids


def _now() -> datetime:
    return datetime.now(timezone.utc)


class FYDPService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session
        self._rules_cache: dict[UUID, PolicyRules] = {}

    # ── Policy ────────────────────────────────────────────────────────────────

    async def active_policy(self, org_id: UUID) -> FYDPPolicy:
        """The organization's current guidebook; v2.1 is installed on first use."""
        policy = (
            await self._db.execute(
                select(FYDPPolicy).where(
                    FYDPPolicy.organization_id == org_id, FYDPPolicy.is_active.is_(True)
                )
            )
        ).scalar_one_or_none()
        if policy is not None:
            return policy
        policy = FYDPPolicy(
            organization_id=org_id,
            version=GUIDEBOOK_V2_1_VERSION,
            title=GUIDEBOOK_V2_1_TITLE,
            effective_date=GUIDEBOOK_V2_1_EFFECTIVE,
            is_active=True,
            rules=GUIDEBOOK_V2_1.model_dump(mode="json"),
        )
        self._db.add(policy)
        await self._db.flush()
        return policy

    def rules(self, policy: FYDPPolicy) -> PolicyRules:
        if policy.id not in self._rules_cache:
            self._rules_cache[policy.id] = PolicyRules.model_validate(policy.rules)
        return self._rules_cache[policy.id]

    async def _policy(self, policy_id: UUID) -> FYDPPolicy:
        return (
            await self._db.execute(select(FYDPPolicy).where(FYDPPolicy.id == policy_id))
        ).scalar_one()

    async def policy_response(self, org_id: UUID) -> s.PolicyResponse:
        policy = await self.active_policy(org_id)
        await self._db.commit()
        rules = self.rules(policy)
        return s.PolicyResponse(
            id=policy.id,
            version=policy.version,
            title=policy.title,
            effective_date=policy.effective_date,
            is_active=policy.is_active,
            rules=rules,
            phases=[
                s.PhaseSummary(
                    code=p.code, name=p.name, total_marks=p.total_marks,
                    pass_mark=gates.pass_mark(rules, p.code),
                )
                for p in rules.phases
            ],
        )

    # ── Loading and access ───────────────────────────────────────────────────

    async def _group(self, actor_org: UUID, group_id: UUID) -> FYDPGroup:
        group = (
            await self._db.execute(
                select(FYDPGroup).where(
                    FYDPGroup.id == group_id, FYDPGroup.organization_id == actor_org
                )
            )
        ).scalar_one_or_none()
        if group is None:
            raise FYDPNotFoundError("FYDP group not found.")
        return group

    async def _attempt(self, actor_org: UUID, attempt_id: UUID) -> tuple[FYDPAttempt, FYDPGroup]:
        attempt = (
            await self._db.execute(
                select(FYDPAttempt).where(
                    FYDPAttempt.id == attempt_id, FYDPAttempt.organization_id == actor_org
                )
            )
        ).scalar_one_or_none()
        if attempt is None:
            raise FYDPNotFoundError("Attempt not found.")
        return attempt, await self._group(actor_org, attempt.group_id)

    async def _board_roles(self, user_id: UUID, board_ids: set[UUID]) -> dict[UUID, str]:
        if not board_ids:
            return {}
        rows = await self._db.execute(
            select(FYDPBoardMember.board_id, FYDPBoardMember.member_role).where(
                FYDPBoardMember.user_id == user_id, FYDPBoardMember.board_id.in_(board_ids)
            )
        )
        return {b: r for b, r in rows.all()}

    async def _group_board_ids(self, group_id: UUID) -> set[UUID]:
        rows = await self._db.execute(
            select(FYDPAttempt.board_id).where(
                FYDPAttempt.group_id == group_id, FYDPAttempt.board_id.is_not(None)
            )
        )
        return {b for (b,) in rows.all()}

    @staticmethod
    def _is_supervisor(actor: Actor, group: FYDPGroup) -> bool:
        return actor.user_id in (group.supervisor_user_id, group.co_supervisor_user_id)

    async def _assert_can_view(self, actor: Actor, group: FYDPGroup) -> None:
        if actor.can_read_all and actor.in_scope(group.program_id):
            return
        if self._is_supervisor(actor, group):
            return
        if await self._board_roles(actor.user_id, await self._group_board_ids(group.id)):
            return
        raise FYDPNotFoundError("FYDP group not found.")

    def _assert_manage(self, actor: Actor, program_id: UUID | None = None) -> None:
        if not actor.can_manage:
            raise FYDPForbiddenError("Only the FYDP Committee can do this.")
        if program_id is not None and not actor.in_scope(program_id):
            raise FYDPForbiddenError("This program is outside your scope.")

    def _assert_supervisor_or_manage(self, actor: Actor, group: FYDPGroup) -> None:
        if actor.can_manage and actor.in_scope(group.program_id):
            return
        if self._is_supervisor(actor, group):
            return
        raise FYDPForbiddenError("Only the group's supervisor or the FYDP Committee can do this.")

    async def _users(self, org_id: UUID, ids: set[UUID | None]) -> dict[UUID, User]:
        ids = {i for i in ids if i is not None}
        if not ids:
            return {}
        rows = await self._db.execute(
            select(User).where(User.organization_id == org_id, User.id.in_(ids))
        )
        return {u.id: u for u in rows.scalars().all()}

    @staticmethod
    def _person(user: User | None) -> s.PersonRef | None:
        if user is None:
            return None
        return s.PersonRef(
            id=user.id, full_name=user.full_name, email=user.email, designation=user.designation
        )

    async def _assert_staff(self, org_id: UUID, user_ids: set[UUID | None]) -> None:
        wanted = {u for u in user_ids if u is not None}
        found = await self._users(org_id, wanted)
        missing = wanted - set(found)
        if missing:
            raise FYDPInvalidError("A selected staff member does not exist in this organization.")
        if any(u.status != "ACTIVE" or u.linked_student_id is not None for u in found.values()):
            raise FYDPInvalidError("Supervisors and board members must be active staff accounts.")

    async def _assert_in_org(self, model, row_id: UUID | None, org_id: UUID, what: str) -> None:
        if row_id is None:
            return
        found = (
            await self._db.execute(
                select(model.id).where(model.id == row_id, model.organization_id == org_id)
            )
        ).scalar_one_or_none()
        if found is None:
            raise FYDPInvalidError(f"{what} not found.")

    # ── Gate facts ────────────────────────────────────────────────────────────

    async def _gate_for(self, group: FYDPGroup, attempt: FYDPAttempt) -> gates.GateResult:
        results = await self._gates_for([(group, attempt)])
        return results[attempt.id]

    async def _gates_for(
        self, pairs: list[tuple[FYDPGroup, FYDPAttempt]]
    ) -> dict[UUID, gates.GateResult]:
        """Evaluate the gate of many attempts with a fixed number of queries."""
        if not pairs:
            return {}
        group_ids = {g.id for g, _ in pairs}
        attempt_ids = {a.id for _, a in pairs}

        members: dict[UUID, list[UUID]] = defaultdict(list)
        names: dict[UUID, str] = {}
        for gid, sid, name, number in (
            await self._db.execute(
                select(
                    FYDPGroupMember.group_id, Student.id, Student.full_name,
                    Student.student_id_number,
                )
                .join(Student, Student.id == FYDPGroupMember.student_id)
                .where(
                    FYDPGroupMember.group_id.in_(group_ids), FYDPGroupMember.status == "ACTIVE"
                )
                .order_by(Student.student_id_number)
            )
        ).all():
            members[gid].append(sid)
            names[sid] = f"{name} ({number})"

        deliverables: dict[UUID, dict[str, str]] = defaultdict(dict)
        for gid, code, status in (
            await self._db.execute(
                select(FYDPDeliverable.group_id, FYDPDeliverable.code, FYDPDeliverable.status)
                .where(FYDPDeliverable.group_id.in_(group_ids))
            )
        ).all():
            deliverables[gid][code] = status

        meetings: dict[UUID, dict[str, int]] = defaultdict(dict)
        for gid, phase, n in (
            await self._db.execute(
                select(
                    FYDPSupervisionMeeting.group_id, FYDPSupervisionMeeting.phase, func.count()
                )
                .where(FYDPSupervisionMeeting.group_id.in_(group_ids))
                .group_by(FYDPSupervisionMeeting.group_id, FYDPSupervisionMeeting.phase)
            )
        ).all():
            meetings[gid][phase] = n

        board_ids = {a.board_id for _, a in pairs if a.board_id is not None}
        external_boards: set[UUID] = set()
        if board_ids:
            external_boards = {
                b for (b,) in (
                    await self._db.execute(
                        select(FYDPBoardMember.board_id).where(
                            FYDPBoardMember.board_id.in_(board_ids),
                            FYDPBoardMember.member_role == "EXTERNAL_EXAMINER",
                        )
                    )
                ).all()
            }

        marks: dict[UUID, dict[tuple[UUID, str, str], Decimal]] = defaultdict(dict)
        for m in (
            await self._db.execute(select(FYDPMark).where(FYDPMark.attempt_id.in_(attempt_ids)))
        ).scalars():
            marks[m.attempt_id][(m.student_id, m.evaluator_role, m.co_code)] = Decimal(
                str(m.marks)
            )

        readiness = {
            r.attempt_id: r
            for r in (
                await self._db.execute(
                    select(FYDPReadinessCheck).where(
                        FYDPReadinessCheck.attempt_id.in_(attempt_ids)
                    )
                )
            ).scalars()
        }

        out: dict[UUID, gates.GateResult] = {}
        for group, attempt in pairs:
            policy_rules = self.rules(await self._policy(group.policy_id))
            r = readiness.get(attempt.id)
            facts = gates.GateFacts(
                checkpoint=attempt.checkpoint,
                member_ids=members.get(group.id, []),
                member_names=names,
                supervisor_assigned=group.supervisor_user_id is not None,
                deliverables=deliverables.get(group.id, {}),
                meetings=meetings.get(group.id, {}),
                board_assigned=attempt.board_id is not None,
                board_has_external=attempt.board_id in external_boards,
                supervisor_recommended=attempt.supervisor_recommended_at is not None,
                marks=marks.get(attempt.id, {}),
                readiness_checklist=dict(r.checklist) if r is not None else None,
                plagiarism_pct=(
                    Decimal(str(r.plagiarism_pct))
                    if r is not None and r.plagiarism_pct is not None else None
                ),
                ai_content_pct=(
                    Decimal(str(r.ai_content_pct))
                    if r is not None and r.ai_content_pct is not None else None
                ),
            )
            out[attempt.id] = gates.evaluate_gate(policy_rules, facts)
        return out

    @staticmethod
    def _gate_response(result: gates.GateResult) -> s.GateResponse:
        return s.GateResponse(
            checkpoint=result.checkpoint,
            passed=result.passed,
            blockers=result.blockers,
            total_marks=result.total_marks,
            pass_mark=result.pass_mark,
            students=[
                s.StudentStandingResponse(
                    student_id=x.student_id, total=x.total, complete=x.complete, passed=x.passed
                )
                for x in result.students
            ],
        )

    @staticmethod
    def _gate_for_student(
        gate: s.GateResponse, members: list, viewer_student_id: UUID
    ) -> s.GateResponse:
        """Drop what the gate says about other members' marks."""
        others = [
            f"{st.full_name} ({st.student_id_number})"
            for _, st in members if st.id != viewer_student_id
        ]
        kept = [b for b in gate.blockers if not any(name in b for name in others)]
        if len(kept) < len(gate.blockers):
            kept.append("Marks for other members of the group are incomplete or under the pass mark.")
        return gate.model_copy(update={
            "blockers": kept,
            "students": [x for x in gate.students if x.student_id == viewer_student_id],
        })

    # ── Groups ────────────────────────────────────────────────────────────────

    async def _next_code(self, org_id: UUID) -> str:
        year = _now().year
        count = (
            await self._db.execute(
                select(func.count()).select_from(FYDPGroup).where(
                    FYDPGroup.organization_id == org_id
                )
            )
        ).scalar_one()
        n = count + 1
        while True:
            code = f"FYDP-{year}-{n:03d}"
            taken = (
                await self._db.execute(
                    select(FYDPGroup.id).where(
                        FYDPGroup.organization_id == org_id, FYDPGroup.code == code
                    )
                )
            ).scalar_one_or_none()
            if taken is None:
                return code
            n += 1

    async def _assert_students_free(
        self, org_id: UUID, student_ids: list[UUID], exclude_group: UUID | None = None
    ) -> None:
        if not student_ids:
            return
        found = (
            await self._db.execute(
                select(Student.id).where(
                    Student.organization_id == org_id, Student.id.in_(student_ids)
                )
            )
        ).scalars().all()
        if len(set(found)) != len(set(student_ids)):
            raise FYDPInvalidError("A selected student does not exist in this organization.")
        busy = (
            await self._db.execute(
                select(Student.student_id_number, FYDPGroup.code)
                .join(FYDPGroupMember, FYDPGroupMember.student_id == Student.id)
                .join(FYDPGroup, FYDPGroup.id == FYDPGroupMember.group_id)
                .where(
                    FYDPGroupMember.student_id.in_(student_ids),
                    FYDPGroupMember.status == "ACTIVE",
                    FYDPGroup.id != exclude_group if exclude_group else true(),
                )
            )
        ).all()
        if busy:
            listed = ", ".join(f"{sid} (in {code})" for sid, code in busy)
            raise FYDPConflictError(f"Already in an active FYDP group: {listed}.")

    async def create_group(self, actor: Actor, body: s.GroupCreate) -> FYDPGroup:
        self._assert_manage(actor, body.program_id)
        await self._assert_in_org(Program, body.program_id, actor.org_id, "Program")
        await self._assert_in_org(Batch, body.batch_id, actor.org_id, "Batch")
        await self._assert_in_org(AcademicTerm, body.academic_term_id, actor.org_id, "Term")
        await self._assert_staff(actor.org_id, {body.supervisor_user_id, body.co_supervisor_user_id})
        await self._assert_students_free(actor.org_id, body.student_ids)

        code = (body.code or "").strip() or await self._next_code(actor.org_id)
        clash = (
            await self._db.execute(
                select(FYDPGroup.id).where(
                    FYDPGroup.organization_id == actor.org_id, FYDPGroup.code == code
                )
            )
        ).scalar_one_or_none()
        if clash is not None:
            raise FYDPConflictError(f"Group code {code} is already used.")

        policy = await self.active_policy(actor.org_id)
        group = FYDPGroup(
            organization_id=actor.org_id,
            program_id=body.program_id,
            batch_id=body.batch_id,
            policy_id=policy.id,
            code=code,
            title=body.title.strip(),
            problem_statement=body.problem_statement,
            supervisor_user_id=body.supervisor_user_id,
            co_supervisor_user_id=body.co_supervisor_user_id,
            stage="PROPOSAL",
            created_by_user_id=actor.user_id,
        )
        self._db.add(group)
        await self._db.flush()
        for sid in dict.fromkeys(body.student_ids):
            self._db.add(
                FYDPGroupMember(organization_id=actor.org_id, group_id=group.id, student_id=sid)
            )
        self._db.add(
            FYDPAttempt(
                organization_id=actor.org_id,
                group_id=group.id,
                checkpoint="PROPOSAL",
                attempt_no=1,
                academic_term_id=body.academic_term_id,
            )
        )
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id, action="FYDP_GROUP_CREATED",
            org_id=actor.org_id, actor_user_id=actor.user_id, after_status="PROPOSAL",
            extra={"code": code, "members": len(body.student_ids)},
        )
        if body.supervisor_user_id:
            self._notify(
                actor.org_id, body.supervisor_user_id, "FYDP_SUPERVISOR_ASSIGNED",
                f"You supervise FYDP group {code}", group.title, group.id,
            )
        await self._db.commit()
        return group

    async def update_group(self, actor: Actor, group_id: UUID, body: s.GroupUpdate) -> FYDPGroup:
        group = await self._group(actor.org_id, group_id)
        self._assert_manage(actor, group.program_id)
        data = body.model_dump(exclude_unset=True)
        if "batch_id" in data:
            await self._assert_in_org(Batch, data["batch_id"], actor.org_id, "Batch")
        await self._assert_staff(
            actor.org_id, {data.get("supervisor_user_id"), data.get("co_supervisor_user_id")}
        )
        old_supervisor = group.supervisor_user_id
        for key, value in data.items():
            setattr(group, key, value.strip() if key == "title" and value else value)
        if group.supervisor_user_id and group.supervisor_user_id != old_supervisor:
            self._notify(
                actor.org_id, group.supervisor_user_id, "FYDP_SUPERVISOR_ASSIGNED",
                f"You supervise FYDP group {group.code}", group.title, group.id,
            )
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id, action="FYDP_GROUP_UPDATED",
            org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={k: str(v) for k, v in data.items()},
        )
        await self._db.commit()
        return group

    async def add_member(self, actor: Actor, group_id: UUID, student_id: UUID) -> None:
        group = await self._group(actor.org_id, group_id)
        self._assert_manage(actor, group.program_id)
        await self._assert_students_free(actor.org_id, [student_id])
        existing = (
            await self._db.execute(
                select(FYDPGroupMember).where(
                    FYDPGroupMember.group_id == group.id, FYDPGroupMember.student_id == student_id
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.status, existing.left_at = "ACTIVE", None
        else:
            self._db.add(
                FYDPGroupMember(
                    organization_id=actor.org_id, group_id=group.id, student_id=student_id
                )
            )
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id, action="FYDP_MEMBER_ADDED",
            org_id=actor.org_id, actor_user_id=actor.user_id, extra={"student_id": str(student_id)},
        )
        await self._db.commit()

    async def withdraw_member(self, actor: Actor, group_id: UUID, student_id: UUID) -> None:
        group = await self._group(actor.org_id, group_id)
        self._assert_manage(actor, group.program_id)
        member = (
            await self._db.execute(
                select(FYDPGroupMember).where(
                    FYDPGroupMember.group_id == group.id,
                    FYDPGroupMember.student_id == student_id,
                    FYDPGroupMember.status == "ACTIVE",
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise FYDPNotFoundError("This student is not an active member of the group.")
        member.status, member.left_at = "WITHDRAWN", _now()
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id,
            action="FYDP_MEMBER_WITHDRAWN", org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={"student_id": str(student_id)},
        )
        await self._db.commit()

    async def _visible_groups_query(self, actor: Actor):
        q = select(FYDPGroup).where(FYDPGroup.organization_id == actor.org_id)
        if actor.can_read_all:
            if actor.program_ids is not None:
                q = q.where(FYDPGroup.program_id.in_(actor.program_ids))
            return q
        board_groups = (
            select(FYDPAttempt.group_id)
            .join(FYDPBoardMember, FYDPBoardMember.board_id == FYDPAttempt.board_id)
            .where(FYDPBoardMember.user_id == actor.user_id)
        )
        return q.where(
            or_(
                FYDPGroup.supervisor_user_id == actor.user_id,
                FYDPGroup.co_supervisor_user_id == actor.user_id,
                FYDPGroup.id.in_(board_groups),
            )
        )

    async def list_groups(
        self,
        actor: Actor,
        program_id: UUID | None = None,
        stage: str | None = None,
        q: str | None = None,
    ) -> list[s.GroupSummary]:
        query = await self._visible_groups_query(actor)
        if program_id:
            query = query.where(FYDPGroup.program_id == program_id)
        if stage:
            query = query.where(FYDPGroup.stage == stage)
        if q:
            like = f"%{q.strip()}%"
            query = query.where(or_(FYDPGroup.code.ilike(like), FYDPGroup.title.ilike(like)))
        groups = list((await self._db.execute(query.order_by(FYDPGroup.code))).scalars().all())
        if not groups:
            return []
        ids = [g.id for g in groups]

        counts = dict(
            (
                await self._db.execute(
                    select(FYDPGroupMember.group_id, func.count())
                    .where(
                        FYDPGroupMember.group_id.in_(ids), FYDPGroupMember.status == "ACTIVE"
                    )
                    .group_by(FYDPGroupMember.group_id)
                )
            ).all()
        )
        open_attempts = {
            a.group_id: a
            for a in (
                await self._db.execute(
                    select(FYDPAttempt).where(
                        FYDPAttempt.group_id.in_(ids), FYDPAttempt.outcome == "OPEN"
                    )
                )
            ).scalars()
        }
        by_id = {g.id: g for g in groups}
        gate_results = await self._gates_for(
            [(by_id[gid], a) for gid, a in open_attempts.items()]
        )
        users = await self._users(actor.org_id, {g.supervisor_user_id for g in groups})
        out = []
        for g in groups:
            a = open_attempts.get(g.id)
            out.append(
                s.GroupSummary(
                    id=g.id, code=g.code, title=g.title, program_id=g.program_id, stage=g.stage,
                    supervisor=self._person(users.get(g.supervisor_user_id)),
                    member_count=counts.get(g.id, 0),
                    current_attempt_id=a.id if a else None,
                    current_attempt_no=a.attempt_no if a else None,
                    current_term_id=a.academic_term_id if a else None,
                    blocker_count=len(gate_results[a.id].blockers) if a else None,
                    updated_at=g.updated_at,
                )
            )
        return out

    async def group_detail(
        self, actor: Actor | None, group: FYDPGroup, *, viewer_student_id: UUID | None = None
    ) -> s.GroupDetail:
        """The whole group as staff see it, or, with viewer_student_id, as that student may:
        marks are personal, so a student sees only their own."""
        policy = await self._policy(group.policy_id)
        rules = self.rules(policy)
        members = (
            await self._db.execute(
                select(FYDPGroupMember, Student)
                .join(Student, Student.id == FYDPGroupMember.student_id)
                .where(FYDPGroupMember.group_id == group.id)
                .order_by(FYDPGroupMember.status, Student.student_id_number)
            )
        ).all()
        attempts = list(
            (
                await self._db.execute(
                    select(FYDPAttempt)
                    .where(FYDPAttempt.group_id == group.id)
                    .order_by(FYDPAttempt.created_at, FYDPAttempt.attempt_no)
                )
            ).scalars().all()
        )
        current = next((a for a in attempts if a.outcome == "OPEN"), None)
        gate = await self._gate_for(group, current) if current else None
        deliverables = (
            await self._db.execute(
                select(FYDPDeliverable)
                .where(FYDPDeliverable.group_id == group.id)
                .order_by(FYDPDeliverable.phase, FYDPDeliverable.code)
            )
        ).scalars().all()
        meetings = (
            await self._db.execute(
                select(FYDPSupervisionMeeting)
                .where(FYDPSupervisionMeeting.group_id == group.id)
                .order_by(FYDPSupervisionMeeting.met_on)
            )
        ).scalars().all()
        research = (
            await self._db.execute(
                select(FYDPResearchOutput)
                .where(FYDPResearchOutput.group_id == group.id)
                .order_by(FYDPResearchOutput.created_at)
            )
        ).scalars().all()
        users = await self._users(
            group.organization_id, {group.supervisor_user_id, group.co_supervisor_user_id}
        )
        phase_marks = await self._phase_marks(rules, attempts)
        gate_response = self._gate_response(gate) if gate else None
        if viewer_student_id is not None:
            phase_marks = [p for p in phase_marks if p.student_id == viewer_student_id]
            if gate_response is not None:
                gate_response = self._gate_for_student(gate_response, members, viewer_student_id)
        return s.GroupDetail(
            id=group.id, code=group.code, title=group.title,
            problem_statement=group.problem_statement, program_id=group.program_id,
            batch_id=group.batch_id, policy_id=policy.id, policy_version=policy.version,
            stage=group.stage,
            supervisor=self._person(users.get(group.supervisor_user_id)),
            co_supervisor=self._person(users.get(group.co_supervisor_user_id)),
            members=[
                s.MemberResponse(
                    student_id=st.id, student_id_number=st.student_id_number,
                    full_name=st.full_name, status=m.status,
                )
                for m, st in members
            ],
            attempts=[s.AttemptResponse.model_validate(a) for a in attempts],
            current_attempt_id=current.id if current else None,
            gate=gate_response,
            deliverables=[s.DeliverableResponse.model_validate(d) for d in deliverables],
            meetings=[s.MeetingResponse.model_validate(m) for m in meetings],
            research_outputs=[s.ResearchOutputResponse.model_validate(r) for r in research],
            phase_marks=phase_marks,
            can_manage=bool(actor and actor.can_manage and actor.in_scope(group.program_id)),
            is_supervisor=bool(actor and self._is_supervisor(actor, group)),
            created_at=group.created_at, updated_at=group.updated_at,
        )

    async def _phase_marks(
        self, rules: PolicyRules, attempts: list[FYDPAttempt]
    ) -> list[s.PhaseMarksSummary]:
        """Marks of the latest decided attempt at each examined checkpoint."""
        latest: dict[str, FYDPAttempt] = {}
        for a in attempts:
            cp = rules.checkpoint(a.checkpoint)
            if not cp.marks_bearing or a.outcome in ("OPEN", "CANCELLED"):
                continue
            if a.checkpoint not in latest or a.attempt_no > latest[a.checkpoint].attempt_no:
                latest[a.checkpoint] = a
        if not latest:
            return []
        by_attempt = {a.id: a for a in latest.values()}
        sums: dict[tuple[UUID, UUID, str], Decimal] = defaultdict(lambda: _ZERO)
        for m in (
            await self._db.execute(select(FYDPMark).where(FYDPMark.attempt_id.in_(by_attempt)))
        ).scalars():
            sums[(m.attempt_id, m.student_id, m.evaluator_role)] += Decimal(str(m.marks))
        out = []
        students = {(aid, sid) for aid, sid, _ in sums}
        for aid, sid in sorted(students, key=lambda x: (str(x[0]), str(x[1]))):
            a = by_attempt[aid]
            phase = rules.phase(rules.checkpoint(a.checkpoint).phase)
            sup, exam = sums[(aid, sid, "SUPERVISOR")], sums[(aid, sid, "EXAMINER")]
            out.append(
                s.PhaseMarksSummary(
                    phase=phase.code, attempt_id=aid, outcome=a.outcome, student_id=sid,
                    supervisor_total=sup, examiner_total=exam, total=sup + exam,
                    total_marks=phase.total_marks,
                )
            )
        return out

    async def get_group(self, actor: Actor, group_id: UUID) -> s.GroupDetail:
        group = await self._group(actor.org_id, group_id)
        await self._assert_can_view(actor, group)
        return await self.group_detail(actor, group)

    async def my_group(self, user_id: UUID, org_id: UUID) -> s.GroupDetail | None:
        student_id = await self._linked_student(user_id)
        if student_id is None:
            return None
        row = (
            await self._db.execute(
                select(FYDPGroup)
                .join(FYDPGroupMember, FYDPGroupMember.group_id == FYDPGroup.id)
                .where(
                    FYDPGroupMember.student_id == student_id,
                    FYDPGroup.organization_id == org_id,
                )
                .order_by(
                    (FYDPGroupMember.status == "ACTIVE").desc(), FYDPGroupMember.joined_at.desc()
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return await self.group_detail(None, row, viewer_student_id=student_id)

    async def _linked_student(self, user_id: UUID) -> UUID | None:
        return (
            await self._db.execute(select(User.linked_student_id).where(User.id == user_id))
        ).scalar_one_or_none()

    # ── Attempts and decisions ───────────────────────────────────────────────

    async def update_attempt(
        self, actor: Actor, attempt_id: UUID, body: s.AttemptUpdate
    ) -> FYDPAttempt:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        self._assert_manage(actor, group.program_id)
        if attempt.outcome != "OPEN":
            raise FYDPConflictError("This attempt is already decided.")
        data = body.model_dump(exclude_unset=True)
        if data.get("academic_term_id"):
            await self._assert_in_org(AcademicTerm, data["academic_term_id"], actor.org_id, "Term")
        if data.get("section_offering_id"):
            await self._assert_in_org(
                SectionOffering, data["section_offering_id"], actor.org_id, "Course offering"
            )
        if data.get("board_id"):
            board = (
                await self._db.execute(
                    select(FYDPBoard).where(
                        FYDPBoard.id == data["board_id"],
                        FYDPBoard.organization_id == actor.org_id,
                    )
                )
            ).scalar_one_or_none()
            if board is None:
                raise FYDPInvalidError("Board not found.")
            if board.checkpoint != attempt.checkpoint:
                raise FYDPInvalidError(
                    f"That board sits for {board.checkpoint}, not {attempt.checkpoint}."
                )
        for key, value in data.items():
            setattr(attempt, key, value)
        await self._db.commit()
        return attempt

    async def recommend(self, actor: Actor, attempt_id: UUID) -> FYDPAttempt:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        self._assert_supervisor_or_manage(actor, group)
        if attempt.outcome != "OPEN":
            raise FYDPConflictError("This attempt is already decided.")
        attempt.supervisor_recommended_at = _now()
        attempt.supervisor_recommended_by_user_id = actor.user_id
        write_audit_log(
            self._db, entity_type="fydp_attempt", entity_id=attempt.id,
            action="FYDP_RECOMMENDED", org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={"checkpoint": attempt.checkpoint, "group": group.code},
        )
        await self._db.commit()
        return attempt

    async def gate(self, actor: Actor, attempt_id: UUID) -> s.GateResponse:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        await self._assert_can_view(actor, group)
        return self._gate_response(await self._gate_for(group, attempt))

    async def decide(
        self, actor: Actor, attempt_id: UUID, body: s.DecisionRequest
    ) -> s.DecisionResponse:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        self._assert_manage(actor, group.program_id)
        if attempt.outcome != "OPEN":
            raise FYDPConflictError("This attempt is already decided.")
        if body.next_academic_term_id:
            await self._assert_in_org(
                AcademicTerm, body.next_academic_term_id, actor.org_id, "Term"
            )
        rules = self.rules(await self._policy(group.policy_id))
        cp = rules.checkpoint(attempt.checkpoint)

        if body.decision == "APPROVE":
            result = await self._gate_for(group, attempt)
            if not result.passed:
                raise FYDPConflictError("Cannot approve yet: " + " ".join(result.blockers))
            attempt.outcome = "APPROVED"
            next_cp = rules.next_checkpoint(cp.code)
            next_attempt = None
            if next_cp is None:
                group.stage = "COMPLETED"
            else:
                group.stage = next_cp
                same_phase = rules.checkpoint(next_cp).phase == cp.phase
                term = body.next_academic_term_id or (
                    attempt.academic_term_id if same_phase else None
                )
                next_attempt = FYDPAttempt(
                    organization_id=actor.org_id, group_id=group.id, checkpoint=next_cp,
                    attempt_no=1, academic_term_id=term,
                    section_offering_id=(
                        attempt.section_offering_id
                        if same_phase and term == attempt.academic_term_id else None
                    ),
                )
        else:
            attempt.outcome = cp.on_fail
            term = body.next_academic_term_id or (
                None if cp.on_fail == "NEXT_TERM" else attempt.academic_term_id
            )
            next_attempt = FYDPAttempt(
                organization_id=actor.org_id, group_id=group.id, checkpoint=cp.code,
                attempt_no=attempt.attempt_no + 1, academic_term_id=term,
                section_offering_id=(
                    attempt.section_offering_id if term == attempt.academic_term_id else None
                ),
                board_id=attempt.board_id if term == attempt.academic_term_id else None,
            )
        attempt.decision_note = body.note
        attempt.decided_by_user_id = actor.user_id
        attempt.decided_at = _now()
        # The decided attempt must leave OPEN before its successor is inserted
        # (one open attempt per group).
        await self._db.flush()
        if next_attempt is not None:
            self._db.add(next_attempt)
            await self._db.flush()

        write_audit_log(
            self._db, entity_type="fydp_attempt", entity_id=attempt.id,
            action="FYDP_DECISION", org_id=actor.org_id, actor_user_id=actor.user_id,
            before_status="OPEN", after_status=attempt.outcome,
            extra={"group": group.code, "checkpoint": cp.code, "note": body.note},
        )
        await self._notify_group(
            group,
            "FYDP_DECISION",
            f"{group.code}: {cp.name} — {attempt.outcome.replace('_', ' ').lower()}",
            body.note,
        )
        await self._db.commit()
        return s.DecisionResponse(
            attempt=s.AttemptResponse.model_validate(attempt),
            next_attempt=(
                s.AttemptResponse.model_validate(next_attempt) if next_attempt else None
            ),
            stage=group.stage,
        )

    # ── Marks ────────────────────────────────────────────────────────────────

    async def _editable_roles(
        self, actor: Actor, group: FYDPGroup, attempt: FYDPAttempt, rules: PolicyRules
    ) -> set[str]:
        if attempt.outcome != "OPEN":
            return set()
        if actor.can_manage and actor.in_scope(group.program_id):
            return set(EVALUATOR_ROLES)
        roles: set[str] = set()
        if self._is_supervisor(actor, group):
            roles.add("SUPERVISOR")
        if attempt.board_id:
            board_role = (await self._board_roles(actor.user_id, {attempt.board_id})).get(
                attempt.board_id
            )
            phase = rules.phase(rules.checkpoint(attempt.checkpoint).phase)
            if board_role == "EXTERNAL_EXAMINER" or (
                board_role is not None and phase.examiner_kind == "INTERNAL"
            ):
                roles.add("EXAMINER")
        return roles

    async def marks_grid(self, actor: Actor, attempt_id: UUID) -> s.MarksGrid:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        await self._assert_can_view(actor, group)
        rules = self.rules(await self._policy(group.policy_id))
        cp = rules.checkpoint(attempt.checkpoint)
        if not cp.marks_bearing:
            raise FYDPInvalidError(f"No marks are given at the {cp.name}.")
        phase = rules.phase(cp.phase)
        editable = await self._editable_roles(actor, group, attempt, rules)
        columns = [
            s.MarkColumn(
                evaluator_role=role, co_code=co.co, po_code=co.po, max_marks=co.marks,
                can_edit=role in editable,
            )
            for role in EVALUATOR_ROLES
            for co in phase.cos
        ]
        members = (
            await self._db.execute(
                select(Student)
                .join(FYDPGroupMember, FYDPGroupMember.student_id == Student.id)
                .where(
                    FYDPGroupMember.group_id == group.id, FYDPGroupMember.status == "ACTIVE"
                )
                .order_by(Student.student_id_number)
            )
        ).scalars().all()
        values: dict[UUID, dict[str, Decimal]] = defaultdict(dict)
        for m in (
            await self._db.execute(select(FYDPMark).where(FYDPMark.attempt_id == attempt.id))
        ).scalars():
            values[m.student_id][f"{m.evaluator_role}:{m.co_code}"] = Decimal(str(m.marks))
        rows = []
        for st in members:
            v = values.get(st.id, {})
            sup = sum((x for k, x in v.items() if k.startswith("SUPERVISOR:")), _ZERO)
            exam = sum((x for k, x in v.items() if k.startswith("EXAMINER:")), _ZERO)
            rows.append(
                s.MarkRow(
                    student_id=st.id, student_id_number=st.student_id_number,
                    full_name=st.full_name, marks=v, supervisor_total=sup,
                    examiner_total=exam, total=sup + exam,
                )
            )
        return s.MarksGrid(
            attempt_id=attempt.id, phase=phase.code, locked=attempt.outcome != "OPEN",
            columns=columns, rows=rows, total_marks=phase.total_marks,
            pass_mark=gates.pass_mark(rules, phase.code),
        )

    async def upsert_marks(
        self, actor: Actor, attempt_id: UUID, body: s.MarksUpsert
    ) -> s.MarksGrid:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        await self._assert_can_view(actor, group)
        rules = self.rules(await self._policy(group.policy_id))
        cp = rules.checkpoint(attempt.checkpoint)
        if not cp.marks_bearing:
            raise FYDPInvalidError(f"No marks are given at the {cp.name}.")
        if attempt.outcome != "OPEN":
            raise FYDPConflictError("Marks are locked: this attempt has been decided.")
        phase = rules.phase(cp.phase)
        co_max = {c.co: c.marks for c in phase.cos}
        editable = await self._editable_roles(actor, group, attempt, rules)
        active = set(
            (
                await self._db.execute(
                    select(FYDPGroupMember.student_id).where(
                        FYDPGroupMember.group_id == group.id, FYDPGroupMember.status == "ACTIVE"
                    )
                )
            ).scalars().all()
        )
        existing = {
            (m.student_id, m.evaluator_role, m.co_code): m
            for m in (
                await self._db.execute(select(FYDPMark).where(FYDPMark.attempt_id == attempt.id))
            ).scalars()
        }
        for e in body.entries:
            if e.evaluator_role not in editable:
                who = "supervisor" if e.evaluator_role == "SUPERVISOR" else "examiner"
                raise FYDPForbiddenError(f"You cannot enter {who} marks for this group.")
            if e.co_code not in co_max:
                raise FYDPInvalidError(f"{e.co_code} is not assessed in {phase.name}.")
            if e.marks > co_max[e.co_code]:
                raise FYDPInvalidError(
                    f"{e.co_code} carries at most {co_max[e.co_code]} marks from each evaluator."
                )
            if e.student_id not in active:
                raise FYDPInvalidError("Marks can only be given to active members of the group.")
            key = (e.student_id, e.evaluator_role, e.co_code)
            if key in existing:
                existing[key].marks = e.marks
                existing[key].entered_by_user_id = actor.user_id
            else:
                row = FYDPMark(
                    organization_id=actor.org_id, attempt_id=attempt.id,
                    student_id=e.student_id, evaluator_role=e.evaluator_role,
                    co_code=e.co_code, marks=e.marks, entered_by_user_id=actor.user_id,
                )
                self._db.add(row)
                existing[key] = row
        write_audit_log(
            self._db, entity_type="fydp_attempt", entity_id=attempt.id,
            action="FYDP_MARKS_ENTERED", org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={"entries": len(body.entries), "group": group.code},
        )
        await self._db.commit()
        return await self.marks_grid(actor, attempt_id)

    # ── Readiness (Pre-Defense) ──────────────────────────────────────────────

    async def upsert_readiness(
        self, actor: Actor, attempt_id: UUID, body: s.ReadinessUpsert
    ) -> FYDPReadinessCheck:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        if attempt.checkpoint != "PRE_DEFENSE":
            raise FYDPInvalidError("The readiness check belongs to the Pre-Defense.")
        if attempt.outcome != "OPEN":
            raise FYDPConflictError("This Pre-Defense attempt is already decided.")
        on_board = attempt.board_id and (
            await self._board_roles(actor.user_id, {attempt.board_id})
        )
        if not ((actor.can_manage and actor.in_scope(group.program_id)) or on_board):
            raise FYDPForbiddenError("Only the Pre-Defense board or the FYDP Committee can do this.")
        rules = self.rules(await self._policy(group.policy_id))
        unknown = set(body.checklist) - set(rules.readiness_checklist)
        if unknown:
            raise FYDPInvalidError(f"Not a readiness item: {', '.join(sorted(unknown))}.")
        row = (
            await self._db.execute(
                select(FYDPReadinessCheck).where(FYDPReadinessCheck.attempt_id == attempt.id)
            )
        ).scalar_one_or_none()
        if row is None:
            row = FYDPReadinessCheck(organization_id=actor.org_id, attempt_id=attempt.id)
            self._db.add(row)
        row.checklist = {item: bool(body.checklist.get(item)) for item in rules.readiness_checklist}
        row.plagiarism_pct = body.plagiarism_pct
        row.ai_content_pct = body.ai_content_pct
        row.report_url = body.report_url
        row.checked_by_user_id = actor.user_id
        write_audit_log(
            self._db, entity_type="fydp_attempt", entity_id=attempt.id,
            action="FYDP_READINESS_RECORDED", org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={
                "group": group.code,
                "plagiarism_pct": str(body.plagiarism_pct),
                "ai_content_pct": str(body.ai_content_pct),
            },
        )
        await self._db.commit()
        return row

    async def get_readiness(self, actor: Actor, attempt_id: UUID) -> FYDPReadinessCheck | None:
        attempt, group = await self._attempt(actor.org_id, attempt_id)
        await self._assert_can_view(actor, group)
        return (
            await self._db.execute(
                select(FYDPReadinessCheck).where(FYDPReadinessCheck.attempt_id == attempt.id)
            )
        ).scalar_one_or_none()

    # ── Deliverables ─────────────────────────────────────────────────────────

    async def submit_deliverable(
        self, group: FYDPGroup, user_id: UUID, body: s.DeliverableSubmit
    ) -> FYDPDeliverable:
        """Caller has already checked the user may submit for this group."""
        rules = self.rules(await self._policy(group.policy_id))
        known = {d.code for d in rules.phase(body.phase).deliverables}
        if body.code not in known:
            raise FYDPInvalidError(f"{body.code} is not a {rules.phase(body.phase).name} deliverable.")
        row = (
            await self._db.execute(
                select(FYDPDeliverable).where(
                    FYDPDeliverable.group_id == group.id,
                    FYDPDeliverable.phase == body.phase,
                    FYDPDeliverable.code == body.code,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            row = FYDPDeliverable(
                organization_id=group.organization_id, group_id=group.id, phase=body.phase,
                code=body.code, url=body.url,
            )
            self._db.add(row)
        row.url, row.note, row.status = body.url, body.note, "SUBMITTED"
        row.submitted_by_user_id, row.submitted_at = user_id, _now()
        row.reviewed_by_user_id = row.reviewed_at = row.review_comment = None
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id,
            action="FYDP_DELIVERABLE_SUBMITTED", org_id=group.organization_id,
            actor_user_id=user_id, extra={"code": body.code, "phase": body.phase},
        )
        if group.supervisor_user_id and group.supervisor_user_id != user_id:
            self._notify(
                group.organization_id, group.supervisor_user_id, "FYDP_DELIVERABLE_SUBMITTED",
                f"{group.code} submitted a deliverable", body.code, group.id,
            )
        await self._db.commit()
        return row

    async def staff_submit_deliverable(
        self, actor: Actor, group_id: UUID, body: s.DeliverableSubmit
    ) -> FYDPDeliverable:
        group = await self._group(actor.org_id, group_id)
        self._assert_supervisor_or_manage(actor, group)
        return await self.submit_deliverable(group, actor.user_id, body)

    async def student_submit_deliverable(
        self, user_id: UUID, org_id: UUID, body: s.DeliverableSubmit
    ) -> FYDPDeliverable:
        student_id = await self._linked_student(user_id)
        group = None
        if student_id is not None:
            group = (
                await self._db.execute(
                    select(FYDPGroup)
                    .join(FYDPGroupMember, FYDPGroupMember.group_id == FYDPGroup.id)
                    .where(
                        FYDPGroupMember.student_id == student_id,
                        FYDPGroupMember.status == "ACTIVE",
                        FYDPGroup.organization_id == org_id,
                    )
                )
            ).scalar_one_or_none()
        if group is None:
            raise FYDPNotFoundError("You are not in an active FYDP group.")
        if group.stage in ("COMPLETED", "WITHDRAWN"):
            raise FYDPConflictError("This project is closed.")
        return await self.submit_deliverable(group, user_id, body)

    async def review_deliverable(
        self, actor: Actor, deliverable_id: UUID, body: s.DeliverableReview
    ) -> FYDPDeliverable:
        row = (
            await self._db.execute(
                select(FYDPDeliverable).where(
                    FYDPDeliverable.id == deliverable_id,
                    FYDPDeliverable.organization_id == actor.org_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise FYDPNotFoundError("Deliverable not found.")
        group = await self._group(actor.org_id, row.group_id)
        self._assert_supervisor_or_manage(actor, group)
        row.status, row.review_comment = body.status, body.comment
        row.reviewed_by_user_id, row.reviewed_at = actor.user_id, _now()
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id,
            action=f"FYDP_DELIVERABLE_{body.status}", org_id=actor.org_id,
            actor_user_id=actor.user_id, extra={"code": row.code, "comment": body.comment},
        )
        if body.status == "RETURNED":
            await self._notify_group(
                group, "FYDP_DELIVERABLE_RETURNED", f"{group.code}: {row.code} returned",
                body.comment, include_supervisor=False,
            )
        await self._db.commit()
        return row

    # ── Supervision meetings ─────────────────────────────────────────────────

    async def add_meeting(
        self, actor: Actor, group_id: UUID, body: s.MeetingCreate
    ) -> FYDPSupervisionMeeting:
        group = await self._group(actor.org_id, group_id)
        self._assert_supervisor_or_manage(actor, group)
        rules = self.rules(await self._policy(group.policy_id))
        phase = rules.phase(body.phase)
        unknown = {c.item for c in body.checklist} - set(phase.monitoring_checklist)
        if unknown:
            raise FYDPInvalidError(
                f"Not a {phase.name} monitoring item: {', '.join(sorted(unknown))}."
            )
        done = {c.item: c.done for c in body.checklist}
        row = FYDPSupervisionMeeting(
            organization_id=actor.org_id, group_id=group.id, phase=body.phase,
            met_on=body.met_on,
            checklist=[{"item": i, "done": bool(done.get(i))} for i in phase.monitoring_checklist],
            notes=body.notes, recorded_by_user_id=actor.user_id,
        )
        self._db.add(row)
        write_audit_log(
            self._db, entity_type="fydp_group", entity_id=group.id,
            action="FYDP_MEETING_RECORDED", org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={"phase": body.phase, "met_on": body.met_on.isoformat()},
        )
        await self._db.commit()
        return row

    async def delete_meeting(self, actor: Actor, meeting_id: UUID) -> None:
        row = (
            await self._db.execute(
                select(FYDPSupervisionMeeting).where(
                    FYDPSupervisionMeeting.id == meeting_id,
                    FYDPSupervisionMeeting.organization_id == actor.org_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise FYDPNotFoundError("Meeting not found.")
        group = await self._group(actor.org_id, row.group_id)
        self._assert_supervisor_or_manage(actor, group)
        await self._db.delete(row)
        await self._db.commit()

    # ── Research outputs ─────────────────────────────────────────────────────

    async def add_research_output(
        self, actor: Actor, group_id: UUID, body: s.ResearchOutputCreate
    ) -> FYDPResearchOutput:
        group = await self._group(actor.org_id, group_id)
        self._assert_supervisor_or_manage(actor, group)
        row = FYDPResearchOutput(
            organization_id=actor.org_id, group_id=group.id, created_by_user_id=actor.user_id,
            **body.model_dump(),
        )
        self._db.add(row)
        await self._db.commit()
        return row

    async def delete_research_output(self, actor: Actor, output_id: UUID) -> None:
        row = (
            await self._db.execute(
                select(FYDPResearchOutput).where(
                    FYDPResearchOutput.id == output_id,
                    FYDPResearchOutput.organization_id == actor.org_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise FYDPNotFoundError("Research output not found.")
        group = await self._group(actor.org_id, row.group_id)
        self._assert_supervisor_or_manage(actor, group)
        await self._db.delete(row)
        await self._db.commit()

    # ── Boards ────────────────────────────────────────────────────────────────

    async def _board(self, org_id: UUID, board_id: UUID) -> FYDPBoard:
        board = (
            await self._db.execute(
                select(FYDPBoard).where(
                    FYDPBoard.id == board_id, FYDPBoard.organization_id == org_id
                )
            )
        ).scalar_one_or_none()
        if board is None:
            raise FYDPNotFoundError("Board not found.")
        return board

    @staticmethod
    def _check_members(members: list[s.BoardMemberIn]) -> None:
        ids = [m.user_id for m in members]
        if len(ids) != len(set(ids)):
            raise FYDPInvalidError("A person is listed on the board twice.")

    async def create_board(self, actor: Actor, body: s.BoardCreate) -> s.BoardResponse:
        self._assert_manage(actor, body.program_id)
        await self._assert_in_org(Program, body.program_id, actor.org_id, "Program")
        await self._assert_in_org(AcademicTerm, body.academic_term_id, actor.org_id, "Term")
        self._check_members(body.members)
        await self._assert_staff(actor.org_id, {m.user_id for m in body.members})
        board = FYDPBoard(
            organization_id=actor.org_id, program_id=body.program_id,
            academic_term_id=body.academic_term_id, checkpoint=body.checkpoint,
            name=body.name.strip(), scheduled_at=body.scheduled_at, venue=body.venue,
            created_by_user_id=actor.user_id,
        )
        self._db.add(board)
        await self._db.flush()
        for m in body.members:
            self._db.add(
                FYDPBoardMember(board_id=board.id, user_id=m.user_id, member_role=m.member_role)
            )
            self._notify(
                actor.org_id, m.user_id, "FYDP_BOARD_ASSIGNED",
                f"You sit on the FYDP board {board.name}", m.member_role.replace("_", " ").title(),
                board.id, entity_type="fydp_board",
            )
        write_audit_log(
            self._db, entity_type="fydp_board", entity_id=board.id, action="FYDP_BOARD_CREATED",
            org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={"checkpoint": body.checkpoint, "members": len(body.members)},
        )
        await self._db.commit()
        return await self.board_response(actor, board)

    async def replace_board_members(
        self, actor: Actor, board_id: UUID, body: s.BoardMembersReplace
    ) -> s.BoardResponse:
        board = await self._board(actor.org_id, board_id)
        self._assert_manage(actor, board.program_id)
        self._check_members(body.members)
        await self._assert_staff(actor.org_id, {m.user_id for m in body.members})
        before = set(
            (
                await self._db.execute(
                    select(FYDPBoardMember.user_id).where(FYDPBoardMember.board_id == board.id)
                )
            ).scalars().all()
        )
        await self._db.execute(delete(FYDPBoardMember).where(FYDPBoardMember.board_id == board.id))
        for m in body.members:
            self._db.add(
                FYDPBoardMember(board_id=board.id, user_id=m.user_id, member_role=m.member_role)
            )
            if m.user_id not in before:
                self._notify(
                    actor.org_id, m.user_id, "FYDP_BOARD_ASSIGNED",
                    f"You sit on the FYDP board {board.name}",
                    m.member_role.replace("_", " ").title(), board.id, entity_type="fydp_board",
                )
        write_audit_log(
            self._db, entity_type="fydp_board", entity_id=board.id,
            action="FYDP_BOARD_MEMBERS_SET", org_id=actor.org_id, actor_user_id=actor.user_id,
            extra={"members": [f"{m.user_id}:{m.member_role}" for m in body.members]},
        )
        await self._db.commit()
        return await self.board_response(actor, board)

    async def board_response(self, actor: Actor, board: FYDPBoard) -> s.BoardResponse:
        members = (
            await self._db.execute(
                select(FYDPBoardMember).where(FYDPBoardMember.board_id == board.id)
            )
        ).scalars().all()
        users = await self._users(actor.org_id, {m.user_id for m in members})
        attempts = (
            await self._db.execute(
                select(FYDPAttempt, FYDPGroup)
                .join(FYDPGroup, FYDPGroup.id == FYDPAttempt.group_id)
                .where(FYDPAttempt.board_id == board.id)
                .order_by(FYDPGroup.code, FYDPAttempt.attempt_no)
            )
        ).all()
        order = {"CHAIR": 0, "INTERNAL_EVALUATOR": 1, "EXTERNAL_EXAMINER": 2}
        return s.BoardResponse(
            id=board.id, program_id=board.program_id, academic_term_id=board.academic_term_id,
            checkpoint=board.checkpoint, name=board.name, scheduled_at=board.scheduled_at,
            venue=board.venue,
            members=[
                s.BoardMemberResponse(
                    user_id=m.user_id, member_role=m.member_role,
                    full_name=users[m.user_id].full_name if m.user_id in users else None,
                    email=users[m.user_id].email if m.user_id in users else None,
                )
                for m in sorted(members, key=lambda m: order[m.member_role])
            ],
            attempts=[
                s.BoardAttemptRef(
                    attempt_id=a.id, group_id=g.id, group_code=g.code, group_title=g.title,
                    attempt_no=a.attempt_no, outcome=a.outcome,
                )
                for a, g in attempts
            ],
        )

    async def get_board(self, actor: Actor, board_id: UUID) -> s.BoardResponse:
        board = await self._board(actor.org_id, board_id)
        if not (actor.can_read_all and actor.in_scope(board.program_id)):
            if not await self._board_roles(actor.user_id, {board.id}):
                raise FYDPNotFoundError("Board not found.")
        return await self.board_response(actor, board)

    async def list_boards(
        self, actor: Actor, program_id: UUID | None = None, checkpoint: str | None = None
    ) -> list[s.BoardResponse]:
        q = select(FYDPBoard).where(FYDPBoard.organization_id == actor.org_id)
        if actor.can_read_all:
            if actor.program_ids is not None:
                q = q.where(FYDPBoard.program_id.in_(actor.program_ids))
        else:
            q = q.where(
                FYDPBoard.id.in_(
                    select(FYDPBoardMember.board_id).where(
                        FYDPBoardMember.user_id == actor.user_id
                    )
                )
            )
        if program_id:
            q = q.where(FYDPBoard.program_id == program_id)
        if checkpoint:
            q = q.where(FYDPBoard.checkpoint == checkpoint)
        boards = (await self._db.execute(q.order_by(FYDPBoard.created_at.desc()))).scalars().all()
        return [await self.board_response(actor, b) for b in boards]

    # ── Lookups for the committee's pickers ──────────────────────────────────

    async def lookup_staff(self, actor: Actor, q: str | None) -> list[s.PersonRef]:
        self._assert_manage(actor)
        query = select(User).where(
            User.organization_id == actor.org_id,
            User.status == "ACTIVE",
            User.linked_student_id.is_(None),
        )
        if q:
            like = f"%{q.strip()}%"
            query = query.where(
                or_(User.full_name.ilike(like), User.email.ilike(like),
                    User.employee_id.ilike(like))
            )
        users = (await self._db.execute(query.order_by(User.full_name).limit(25))).scalars()
        return [self._person(u) for u in users]

    async def lookup_students(
        self, actor: Actor, q: str | None, program_id: UUID | None
    ) -> list[s.StudentRef]:
        self._assert_manage(actor)
        query = (
            select(Student, FYDPGroup.code)
            .outerjoin(
                FYDPGroupMember,
                and_(
                    FYDPGroupMember.student_id == Student.id,
                    FYDPGroupMember.status == "ACTIVE",
                ),
            )
            .outerjoin(FYDPGroup, FYDPGroup.id == FYDPGroupMember.group_id)
            .where(Student.organization_id == actor.org_id, Student.status == "ACTIVE")
        )
        if program_id:
            query = query.where(Student.program_id == program_id)
        if q:
            like = f"%{q.strip()}%"
            query = query.where(
                or_(Student.student_id_number.ilike(like), Student.full_name.ilike(like))
            )
        rows = (
            await self._db.execute(query.order_by(Student.student_id_number).limit(25))
        ).all()
        return [
            s.StudentRef(
                id=st.id, student_id_number=st.student_id_number, full_name=st.full_name,
                in_group_code=code,
            )
            for st, code in rows
        ]

    async def lookup_programs(self, actor: Actor) -> list[s.ProgramRef]:
        q = select(Program).where(
            Program.organization_id == actor.org_id, Program.status == "ACTIVE"
        )
        if actor.program_ids is not None:
            q = q.where(Program.id.in_(actor.program_ids))
        rows = (await self._db.execute(q.order_by(Program.acronym))).scalars()
        return [s.ProgramRef(id=p.id, title=p.title, acronym=p.acronym) for p in rows]

    async def lookup_terms(self, actor: Actor) -> list[s.TermRef]:
        rows = (
            await self._db.execute(
                select(AcademicTerm)
                .where(AcademicTerm.organization_id == actor.org_id)
                .order_by(AcademicTerm.start_date.desc())
                .limit(40)
            )
        ).scalars()
        return [s.TermRef(id=t.id, name=t.name, status=t.status) for t in rows]

    async def lookup_courses(self, actor: Actor) -> list[s.FYDPCourseRef]:
        """Final-year thesis/defense courses, with each curriculum that carries them."""
        self._assert_manage(actor)
        pairs = (
            select(CurriculumCourseSlot.curriculum_id, CurriculumCourseSlot.course_id)
            .union(select(SectionOffering.curriculum_id, SectionOffering.course_id))
            .subquery()
        )
        q = (
            select(Curriculum, Course)
            .join(pairs, pairs.c.curriculum_id == Curriculum.id)
            .join(Course, Course.id == pairs.c.course_id)
            .where(
                Course.organization_id == actor.org_id,
                Course.course_type == "THESIS_DEFENSE",
            )
        )
        if actor.program_ids is not None:
            q = q.where(Curriculum.program_id.in_(actor.program_ids))
        rows = (await self._db.execute(q.order_by(Course.code, Curriculum.name))).all()
        counts = dict(
            (
                (cur, crs), n
            )
            for cur, crs, n in (
                await self._db.execute(
                    select(
                        CourseOutcome.curriculum_id, CourseOutcome.course_id, func.count()
                    )
                    .where(CourseOutcome.organization_id == actor.org_id)
                    .group_by(CourseOutcome.curriculum_id, CourseOutcome.course_id)
                )
            ).all()
        )
        return [
            s.FYDPCourseRef(
                curriculum_id=cur.id, curriculum_name=cur.name, course_id=crs.id,
                course_code=crs.code, course_title=crs.title,
                co_count=counts.get((cur.id, crs.id), 0),
            )
            for cur, crs in rows
        ]

    async def lookup_offerings(
        self, actor: Actor, academic_term_id: UUID | None
    ) -> list[s.FYDPOfferingRef]:
        """Offerings of final-year thesis/defense courses, for linking a phase's marks."""
        self._assert_manage(actor)
        enrolled = (
            select(StudentEnrollment.section_offering_id, func.count().label("n"))
            .where(StudentEnrollment.status == "ACTIVE")
            .group_by(StudentEnrollment.section_offering_id)
            .subquery()
        )
        q = (
            select(
                SectionOffering, Course, AcademicTerm, Section, Batch, enrolled.c.n,
                ResultPublication.status,
            )
            .join(Course, Course.id == SectionOffering.course_id)
            .join(AcademicTerm, AcademicTerm.id == SectionOffering.academic_term_id)
            .join(Section, Section.id == SectionOffering.section_id)
            .join(Batch, Batch.id == SectionOffering.batch_id)
            .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
            .outerjoin(enrolled, enrolled.c.section_offering_id == SectionOffering.id)
            .outerjoin(
                ResultPublication, ResultPublication.section_offering_id == SectionOffering.id
            )
            .where(
                SectionOffering.organization_id == actor.org_id,
                Course.course_type == "THESIS_DEFENSE",
            )
        )
        if academic_term_id:
            q = q.where(SectionOffering.academic_term_id == academic_term_id)
        if actor.program_ids is not None:
            q = q.where(Curriculum.program_id.in_(actor.program_ids))
        rows = (
            await self._db.execute(
                q.order_by(AcademicTerm.start_date.desc(), Course.code, Section.name).limit(200)
            )
        ).all()
        return [
            s.FYDPOfferingRef(
                id=o.id,
                # Section first: the label is cut off in a select, and the section is what
                # tells two offerings of the same course apart.
                label=f"{c.code} · Section {sec.name} · {t.name} · Batch {b.name} · {c.title}",
                course_id=c.id, curriculum_id=o.curriculum_id, academic_term_id=t.id,
                enrolled=n or 0, result_status=pub,
            )
            for o, c, t, sec, b, n, pub in rows
        ]

    # ── Notifications ────────────────────────────────────────────────────────

    def _notify(
        self, org_id: UUID, user_id: UUID, kind: str, title: str, body: str | None,
        entity_id: UUID, entity_type: str = "fydp_group",
    ) -> None:
        write_notification(
            self._db, org_id=org_id, recipient_user_id=user_id, notification_type=kind,
            title=title[:255], body=body, entity_type=entity_type, entity_id=entity_id,
        )

    async def _notify_group(
        self, group: FYDPGroup, kind: str, title: str, body: str | None,
        include_supervisor: bool = True,
    ) -> None:
        recipients: set[UUID] = set()
        if include_supervisor:
            recipients |= {
                u for u in (group.supervisor_user_id, group.co_supervisor_user_id) if u
            }
        student_users = (
            await self._db.execute(
                select(User.id)
                .join(FYDPGroupMember, FYDPGroupMember.student_id == User.linked_student_id)
                .where(
                    FYDPGroupMember.group_id == group.id, FYDPGroupMember.status == "ACTIVE"
                )
            )
        ).scalars().all()
        recipients |= set(student_users)
        for uid in recipients:
            self._notify(group.organization_id, uid, kind, title, body, group.id)
