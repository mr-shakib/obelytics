"""
The progression gates of the FYDP guidebook (§3), as pure functions.

A gate says whether a group may pass a checkpoint and, if not, lists every reason
in plain words. The service gathers the facts; this module only judges them, so the
rules can be tested without a database.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.modules.fydp.guidebook import EVALUATOR_ROLES, PolicyRules

_HUNDRED = Decimal("100")


@dataclass
class GateFacts:
    checkpoint: str
    member_ids: list[UUID]
    member_names: dict[UUID, str] = field(default_factory=dict)
    supervisor_assigned: bool = False
    # deliverable code -> status (SUBMITTED / ACCEPTED / RETURNED); missing = not submitted
    deliverables: dict[str, str] = field(default_factory=dict)
    # phase code -> number of recorded supervision meetings
    meetings: dict[str, int] = field(default_factory=dict)
    board_assigned: bool = False
    board_has_external: bool = False
    supervisor_recommended: bool = False
    # (student_id, evaluator_role, co_code) -> marks
    marks: dict[tuple[UUID, str, str], Decimal] = field(default_factory=dict)
    readiness_checklist: dict[str, bool] | None = None
    plagiarism_pct: Decimal | None = None
    ai_content_pct: Decimal | None = None


@dataclass
class StudentStanding:
    student_id: UUID
    total: Decimal
    complete: bool
    passed: bool


@dataclass
class GateResult:
    checkpoint: str
    passed: bool
    blockers: list[str]
    total_marks: Decimal | None = None
    pass_mark: Decimal | None = None
    students: list[StudentStanding] = field(default_factory=list)


def pass_mark(rules: PolicyRules, phase_code: str) -> Decimal:
    total = rules.phase(phase_code).total_marks
    return (total * rules.pass_threshold_pct / _HUNDRED).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def student_standings(rules: PolicyRules, phase_code: str, facts: GateFacts) -> list[StudentStanding]:
    phase = rules.phase(phase_code)
    needed = pass_mark(rules, phase_code)
    out: list[StudentStanding] = []
    for sid in facts.member_ids:
        total = Decimal("0")
        complete = True
        for role in EVALUATOR_ROLES:
            for co in phase.cos:
                value = facts.marks.get((sid, role, co.co))
                if value is None:
                    complete = False
                else:
                    total += value
        out.append(StudentStanding(sid, total, complete, complete and total >= needed))
    return out


def _first_board_checkpoint(rules: PolicyRules, phase_code: str) -> str | None:
    return next(
        (c.code for c in rules.checkpoints if c.phase == phase_code and c.requires_board), None
    )


def evaluate_gate(rules: PolicyRules, facts: GateFacts) -> GateResult:
    cp = rules.checkpoint(facts.checkpoint)
    phase = rules.phase(cp.phase)
    blockers: list[str] = []

    if not facts.member_ids:
        blockers.append("The group has no active members.")
    if not facts.supervisor_assigned:
        blockers.append("No supervisor is assigned.")

    for p in rules.phases:
        for d in p.deliverables:
            if d.due != cp.code:
                continue
            status = facts.deliverables.get(d.code)
            if status is None:
                blockers.append(f"{d.name} has not been submitted.")
            elif status != "ACCEPTED":
                blockers.append(f"{d.name} is {status.lower()}, not accepted.")

    if _first_board_checkpoint(rules, phase.code) == cp.code and phase.min_meetings > 0:
        held = facts.meetings.get(phase.code, 0)
        if held < phase.min_meetings:
            blockers.append(
                f"{held} of {phase.min_meetings} required supervision follow-ups recorded "
                f"for {phase.name}."
            )

    if cp.requires_supervisor_recommendation and not facts.supervisor_recommended:
        blockers.append("The supervisor has not recommended the group for this board.")

    if cp.requires_board and not facts.board_assigned:
        blockers.append("No evaluation board is assigned.")

    result = GateResult(checkpoint=cp.code, passed=False, blockers=blockers)

    if cp.marks_bearing:
        if phase.examiner_kind == "EXTERNAL" and facts.board_assigned and not facts.board_has_external:
            blockers.append("The board has no external examiner.")
        result.total_marks = phase.total_marks
        result.pass_mark = pass_mark(rules, phase.code)
        result.students = student_standings(rules, phase.code, facts)
        for s in result.students:
            name = facts.member_names.get(s.student_id, str(s.student_id))
            if not s.complete:
                blockers.append(f"Marks are incomplete for {name}.")
            elif not s.passed:
                blockers.append(
                    f"{name} has {s.total.quantize(Decimal('0.01'))} of {phase.total_marks}; "
                    "at least "
                    f"{result.pass_mark} ({rules.pass_threshold_pct}%) is required."
                )

    if cp.code == "PRE_DEFENSE":
        if facts.readiness_checklist is None:
            blockers.append("The Pre-Defense readiness check has not been recorded.")
        else:
            for item in rules.readiness_checklist:
                if not facts.readiness_checklist.get(item):
                    blockers.append(f"Readiness item not confirmed: {item}.")
            if facts.plagiarism_pct is None:
                blockers.append("Plagiarism percentage has not been recorded.")
            elif facts.plagiarism_pct >= rules.plagiarism_max_pct:
                blockers.append(
                    f"Plagiarism is {facts.plagiarism_pct}%; it must be under "
                    f"{rules.plagiarism_max_pct}%."
                )
            if facts.ai_content_pct is None:
                blockers.append("AI-content percentage has not been recorded.")
            elif facts.ai_content_pct >= rules.ai_content_max_pct:
                blockers.append(
                    f"AI-related content is {facts.ai_content_pct}%; it must be under "
                    f"{rules.ai_content_max_pct}%."
                )

    result.passed = not blockers
    return result
