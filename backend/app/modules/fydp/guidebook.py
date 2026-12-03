"""
FYDP guidebook rules as data.

The department's FYDP guidebook sets the marks, the 40% migration rule, the
integrity limits, the supervision follow-ups, the deliverables and the CO map for
each phase. This module holds those rules as a validated structure, so a revised
guidebook becomes a new policy version instead of a code change.

`GUIDEBOOK_V2_1` transcribes "The Journey of the Final Year Design Project (FYDP)",
FYDP Guidebook version 2.1, effective 21 September 2025.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Phase = Literal["TITLE_DEFENSE", "PHASE_I", "PHASE_II"]
Checkpoint = Literal["PROPOSAL", "TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE"]
FailOutcome = Literal["REVISION", "MAKE_UP", "NEXT_TERM"]
EvaluatorRole = Literal["SUPERVISOR", "EXAMINER"]

PHASES: tuple[Phase, ...] = ("TITLE_DEFENSE", "PHASE_I", "PHASE_II")
CHECKPOINTS: tuple[Checkpoint, ...] = (
    "PROPOSAL", "TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE",
)
EVALUATOR_ROLES: tuple[EvaluatorRole, ...] = ("SUPERVISOR", "EXAMINER")


class CORule(BaseModel):
    co: str
    po: str
    marks: Decimal = Field(gt=0, description="Marks for this CO from each evaluator")
    domain: str = Field(description="Learning domain levels as printed, e.g. 'C3–C4, P3'")
    knowledge: list[str] = Field(default_factory=list, description="K codes, e.g. ['K3', 'K8']")
    complex_problems: list[str] = Field(
        default_factory=list, description="EP codes that always apply (EP1)"
    )
    complex_problems_note: str | None = None
    complex_activities: list[str] = Field(default_factory=list, description="EA codes")
    assessment_tool: str


class DeliverableRule(BaseModel):
    code: str
    name: str
    due: Checkpoint = Field(description="The checkpoint whose gate needs it accepted")
    items: list[str] = Field(default_factory=list, description="Required contents")


class PhaseRule(BaseModel):
    code: Phase
    name: str
    level_term: str
    supervisor_marks: Decimal
    examiner_marks: Decimal
    examiner_kind: Literal["INTERNAL", "EXTERNAL"]
    min_meetings: int = Field(ge=0)
    max_meetings: int | None = None
    monitoring_checklist: list[str]
    deliverables: list[DeliverableRule]
    cos: list[CORule]

    @property
    def total_marks(self) -> Decimal:
        return self.supervisor_marks + self.examiner_marks

    @model_validator(mode="after")
    def _co_split_matches_each_evaluator(self) -> PhaseRule:
        split = sum((c.marks for c in self.cos), Decimal("0"))
        if split != self.supervisor_marks or split != self.examiner_marks:
            raise ValueError(
                f"{self.code}: the CO marks add up to {split}, but each evaluator gives "
                f"{self.supervisor_marks} (supervisor) and {self.examiner_marks} (examiner)"
            )
        return self


class CheckpointRule(BaseModel):
    code: Checkpoint
    name: str
    phase: Phase
    marks_bearing: bool = Field(description="Marks for the phase are given at this checkpoint")
    requires_board: bool
    requires_supervisor_recommendation: bool
    on_fail: FailOutcome


class PolicyRules(BaseModel):
    pass_threshold_pct: Decimal = Field(gt=0, le=100)
    plagiarism_max_pct: Decimal = Field(gt=0, le=100)
    ai_content_max_pct: Decimal = Field(gt=0, le=100)
    readiness_checklist: list[str]
    phases: list[PhaseRule]
    checkpoints: list[CheckpointRule]

    @model_validator(mode="after")
    def _complete(self) -> PolicyRules:
        if [p.code for p in self.phases] != list(PHASES):
            raise ValueError(f"phases must be exactly {list(PHASES)}, in order")
        if [c.code for c in self.checkpoints] != list(CHECKPOINTS):
            raise ValueError(f"checkpoints must be exactly {list(CHECKPOINTS)}, in order")
        for phase in self.phases:
            marks_at = [c.code for c in self.checkpoints if c.phase == phase.code and c.marks_bearing]
            if len(marks_at) != 1:
                raise ValueError(f"{phase.code} must have exactly one marks-bearing checkpoint")
        return self

    def phase(self, code: str) -> PhaseRule:
        return next(p for p in self.phases if p.code == code)

    def checkpoint(self, code: str) -> CheckpointRule:
        return next(c for c in self.checkpoints if c.code == code)

    def next_checkpoint(self, code: str) -> Checkpoint | None:
        i = CHECKPOINTS.index(code)  # type: ignore[arg-type]
        return CHECKPOINTS[i + 1] if i + 1 < len(CHECKPOINTS) else None

    def all_cos(self) -> list[CORule]:
        """Every CO once, in CO-number order (CO10 is assessed in two phases)."""
        seen: dict[str, CORule] = {}
        for p in self.phases:
            for c in p.cos:
                seen.setdefault(c.co, c)
        return sorted(seen.values(), key=lambda c: int("".join(ch for ch in c.co if ch.isdigit())))


_EP_ALL = ["EP1"]
_EP_NOTE = "EP1 & EP2–EP7 (some or more)"

GUIDEBOOK_V2_1_VERSION = "2.1"
GUIDEBOOK_V2_1_TITLE = "The Journey of the Final Year Design Project (FYDP)"
GUIDEBOOK_V2_1_EFFECTIVE = date(2025, 9, 21)

GUIDEBOOK_V2_1 = PolicyRules(
    pass_threshold_pct=Decimal("40"),
    plagiarism_max_pct=Decimal("30"),
    ai_content_max_pct=Decimal("25"),
    readiness_checklist=[
        "100% system functionality",
        "Complete thesis documentation",
        "Validated results",
        "Plagiarism detection for academic integrity",
        "Proper EP, K, EA mapping",
        "All implementation, documentation and mapping requirements complete",
    ],
    phases=[
        PhaseRule(
            code="TITLE_DEFENSE",
            name="Title Defense",
            level_term="Level 4 Term 1",
            supervisor_marks=Decimal("10"),
            examiner_marks=Decimal("10"),
            examiner_kind="INTERNAL",
            min_meetings=2,
            max_meetings=2,
            monitoring_checklist=[
                "Problem complexity validation",
                "Literature depth verification",
                "Objective-methodology alignment",
                "Feasibility confirmation",
                "Scope refinement",
            ],
            deliverables=[
                DeliverableRule(code="PROPOSAL_APPROVAL_FORM", name="Proposal Approval Form",
                                due="PROPOSAL"),
                DeliverableRule(code="PROPOSAL_DOCUMENT", name="Structured Proposal Document",
                                due="TITLE_DEFENSE"),
                DeliverableRule(code="TITLE_EVALUATION_REPORT",
                                name="Title Phase Evaluation Report", due="TITLE_DEFENSE"),
                DeliverableRule(code="CO_PO_MAPPING", name="CO–PO Mapping", due="TITLE_DEFENSE"),
            ],
            cos=[
                CORule(co="CO1", po="PO1", marks=Decimal("3"), domain="C2–C3",
                       knowledge=["K3", "K8"], complex_problems=_EP_ALL,
                       complex_problems_note=_EP_NOTE, assessment_tool="Report & Presentation"),
                CORule(co="CO2", po="PO2", marks=Decimal("2"), domain="C3–C4",
                       knowledge=["K3", "K4", "K8"], complex_problems=_EP_ALL,
                       complex_problems_note=_EP_NOTE, assessment_tool="Report & Presentation"),
                CORule(co="CO3", po="PO4", marks=Decimal("5"), domain="C3–C4",
                       knowledge=["K7", "K8"], complex_problems=_EP_ALL,
                       complex_problems_note=_EP_NOTE, assessment_tool="Report & Presentation"),
            ],
        ),
        PhaseRule(
            code="PHASE_I",
            name="Phase-I",
            level_term="Level 4 Term 2",
            supervisor_marks=Decimal("15"),
            examiner_marks=Decimal("15"),
            examiner_kind="INTERNAL",
            min_meetings=2,
            max_meetings=3,
            monitoring_checklist=[
                "Methodology correctness",
                "Prototype or partial development",
                "Data plan and analysis methods",
                "Timeline adherence",
                "Risk mitigation strategy",
                "Documentation consistency",
            ],
            deliverables=[
                DeliverableRule(code="PHASE_I_PRESENTATION", name="Phase-I Presentation",
                                due="PHASE_I"),
                DeliverableRule(
                    code="PHASE_I_PROGRESS_REPORT",
                    name="Phase-I Progress Report",
                    due="PHASE_I",
                    items=[
                        "Gap Analysis",
                        "Refined Objectives",
                        "Methodology Selection",
                        "Data Plan",
                        "Preliminary Results",
                        "Challenges & Mitigation",
                        "Project Management & Financial Analysis",
                        "Engineering Standards Consideration",
                    ],
                ),
            ],
            cos=[
                CORule(co="CO4", po="PO11", marks=Decimal("3"), domain="C4–C5, A3–A4",
                       assessment_tool="Report & Presentation"),
                CORule(co="CO6", po="PO5", marks=Decimal("8"), domain="C3–C5, P3",
                       complex_problems=_EP_ALL, complex_problems_note=_EP_NOTE,
                       assessment_tool="Report, Presentation & Project"),
                CORule(co="CO7", po="PO6", marks=Decimal("2"), domain="C3–C4",
                       knowledge=["K6", "K7"], complex_problems=_EP_ALL,
                       complex_problems_note=_EP_NOTE, assessment_tool="Report & Project"),
                CORule(co="CO10", po="PO9", marks=Decimal("2"), domain="A4–A5",
                       assessment_tool="Project"),
            ],
        ),
        PhaseRule(
            code="PHASE_II",
            name="Phase-II",
            level_term="Level 4 Term 3",
            supervisor_marks=Decimal("25"),
            examiner_marks=Decimal("25"),
            examiner_kind="EXTERNAL",
            # The guidebook asks for structured reviews in Phase-II without a number.
            min_meetings=0,
            max_meetings=None,
            monitoring_checklist=[
                "Complete implementation",
                "Testing and benchmarking",
                "Documentation quality",
                "Engineering mapping completeness",
                "Sustainability analysis",
            ],
            deliverables=[
                DeliverableRule(code="THESIS_BOOK", name="Final Thesis Book", due="PRE_DEFENSE"),
                DeliverableRule(code="ENGINEERING_MAPPING",
                                name="Full Engineering Mapping (EP, Knowledge Profile, EA)",
                                due="PRE_DEFENSE"),
                DeliverableRule(code="FINAL_PRESENTATION", name="Final Presentation",
                                due="FINAL_DEFENSE"),
                DeliverableRule(code="FINAL_DEMONSTRATION", name="Final Demonstration",
                                due="FINAL_DEFENSE"),
            ],
            cos=[
                CORule(co="CO5", po="PO3", marks=Decimal("8"), domain="C3–C4, P3",
                       knowledge=["K4", "K5"], complex_problems=_EP_ALL,
                       complex_problems_note=_EP_NOTE,
                       assessment_tool="Report, Presentation & Project"),
                CORule(co="CO8", po="PO7", marks=Decimal("5"), domain="C2–C5, A3–A4",
                       knowledge=["K7"], complex_problems=_EP_ALL,
                       complex_problems_note=_EP_NOTE, assessment_tool="Report & Project"),
                CORule(co="CO9", po="PO8", marks=Decimal("3"), domain="C3, A3–A4",
                       assessment_tool="Report"),
                CORule(co="CO10", po="PO9", marks=Decimal("2"), domain="A4–A5",
                       assessment_tool="Project"),
                CORule(co="CO11", po="PO10", marks=Decimal("4"), domain="P1–P2, A1–A3",
                       complex_activities=["EA1", "EA2", "EA3", "EA4", "EA5"],
                       assessment_tool="Report, Presentation & Project"),
                CORule(co="CO12", po="PO12", marks=Decimal("3"), domain="A5",
                       assessment_tool="Report & Project"),
            ],
        ),
    ],
    checkpoints=[
        CheckpointRule(code="PROPOSAL", name="Proposal approval", phase="TITLE_DEFENSE",
                       marks_bearing=False, requires_board=False,
                       requires_supervisor_recommendation=False, on_fail="REVISION"),
        CheckpointRule(code="TITLE_DEFENSE", name="Title Defense board", phase="TITLE_DEFENSE",
                       marks_bearing=True, requires_board=True,
                       requires_supervisor_recommendation=True, on_fail="REVISION"),
        CheckpointRule(code="PHASE_I", name="Phase-I board", phase="PHASE_I",
                       marks_bearing=True, requires_board=True,
                       requires_supervisor_recommendation=False, on_fail="MAKE_UP"),
        CheckpointRule(code="PRE_DEFENSE", name="Pre-Defense readiness gate", phase="PHASE_II",
                       marks_bearing=False, requires_board=True,
                       requires_supervisor_recommendation=True, on_fail="MAKE_UP"),
        CheckpointRule(code="FINAL_DEFENSE", name="Final Defense board", phase="PHASE_II",
                       marks_bearing=True, requires_board=True,
                       requires_supervisor_recommendation=False, on_fail="NEXT_TERM"),
    ],
)


def expand_domain_levels(domain: str) -> list[str]:
    """'C3–C5, P3' -> ['C3', 'C4', 'C5', 'P3']; 'P1–P2, A1–A3' -> P1, P2, A1, A2, A3."""
    levels: list[str] = []
    for part in domain.replace("-", "–").split(","):
        part = part.strip()
        if not part:
            continue
        if "–" in part:
            start, end = (s.strip() for s in part.split("–", 1))
            prefix = start[0]
            lo, hi = int(start[1:]), int(end[1:] if end[0].isalpha() else end)
            levels.extend(f"{prefix}{n}" for n in range(lo, hi + 1))
        else:
            levels.append(part)
    return levels
