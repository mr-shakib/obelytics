"""The FYDP guidebook v2.1 as data, and the progression gates that read it."""

from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.fydp.gates import GateFacts, evaluate_gate, pass_mark
from app.modules.fydp.guidebook import GUIDEBOOK_V2_1, PolicyRules, expand_domain_levels

R = GUIDEBOOK_V2_1


# ── The guidebook transcription ──────────────────────────────────────────────

def test_marks_follow_the_guidebook():
    totals = {p.code: (p.supervisor_marks, p.examiner_marks) for p in R.phases}
    assert totals == {
        "TITLE_DEFENSE": (10, 10),
        "PHASE_I": (15, 15),
        "PHASE_II": (25, 25),
    }
    assert sum(p.total_marks for p in R.phases) == 100
    assert [pass_mark(R, p) for p in ("TITLE_DEFENSE", "PHASE_I", "PHASE_II")] == [8, 12, 20]


def test_co_wise_distribution_matches_the_guidebook_table():
    split = {p.code: {c.co: c.marks for c in p.cos} for p in R.phases}
    assert split["TITLE_DEFENSE"] == {"CO1": 3, "CO2": 2, "CO3": 5}
    assert split["PHASE_I"] == {"CO4": 3, "CO6": 8, "CO7": 2, "CO10": 2}
    assert split["PHASE_II"] == {"CO5": 8, "CO8": 5, "CO9": 3, "CO10": 2, "CO11": 4, "CO12": 3}


def test_all_twelve_cos_cover_all_twelve_pos():
    cos = R.all_cos()
    assert [c.co for c in cos] == [f"CO{n}" for n in range(1, 13)]
    assert sorted(c.po for c in cos) == sorted(f"PO{n}" for n in range(1, 13))
    assert R.phase("PHASE_II").examiner_kind == "EXTERNAL"
    assert next(c for c in cos if c.co == "CO11").complex_activities == [
        "EA1", "EA2", "EA3", "EA4", "EA5"
    ]


def test_a_policy_whose_co_split_does_not_add_up_is_rejected():
    data = R.model_dump(mode="json")
    data["phases"][0]["cos"][0]["marks"] = "4"  # CO1 3 -> 4: the split becomes 11 of 10
    with pytest.raises(ValidationError, match="add up to 11"):
        PolicyRules.model_validate(data)


@pytest.mark.parametrize(
    "printed, levels",
    [
        ("C2–C3", ["C2", "C3"]),
        ("C3–C5, P3", ["C3", "C4", "C5", "P3"]),
        ("P1–P2, A1–A3", ["P1", "P2", "A1", "A2", "A3"]),
        ("C3, A3–A4", ["C3", "A3", "A4"]),
        ("A5", ["A5"]),
    ],
)
def test_learning_domain_ranges_expand(printed, levels):
    assert expand_domain_levels(printed) == levels


# ── Gates ─────────────────────────────────────────────────────────────────────

def _marks(students, phase, sup_fraction=Decimal("1"), exam_fraction=Decimal("1")):
    out = {}
    for sid in students:
        for co in R.phase(phase).cos:
            out[(sid, "SUPERVISOR", co.co)] = (co.marks * sup_fraction).quantize(Decimal("0.01"))
            out[(sid, "EXAMINER", co.co)] = (co.marks * exam_fraction).quantize(Decimal("0.01"))
    return out


def _ready_title_defense(students):
    return GateFacts(
        checkpoint="TITLE_DEFENSE",
        member_ids=students,
        supervisor_assigned=True,
        deliverables={
            "PROPOSAL_APPROVAL_FORM": "ACCEPTED",
            "PROPOSAL_DOCUMENT": "ACCEPTED",
            "TITLE_EVALUATION_REPORT": "ACCEPTED",
            "CO_PO_MAPPING": "ACCEPTED",
        },
        meetings={"TITLE_DEFENSE": 2},
        board_assigned=True,
        supervisor_recommended=True,
        marks=_marks(students, "TITLE_DEFENSE"),
    )


def test_proposal_needs_supervisor_members_and_the_approval_form():
    result = evaluate_gate(R, GateFacts(checkpoint="PROPOSAL", member_ids=[]))
    assert not result.passed
    assert "The group has no active members." in result.blockers
    assert "No supervisor is assigned." in result.blockers
    assert "Proposal Approval Form has not been submitted." in result.blockers

    ok = evaluate_gate(R, GateFacts(
        checkpoint="PROPOSAL", member_ids=[uuid4()], supervisor_assigned=True,
        deliverables={"PROPOSAL_APPROVAL_FORM": "ACCEPTED"},
    ))
    assert ok.passed, ok.blockers


def test_title_defense_passes_when_every_condition_holds():
    students = [uuid4(), uuid4()]
    result = evaluate_gate(R, _ready_title_defense(students))
    assert result.passed, result.blockers
    assert result.total_marks == 20 and result.pass_mark == 8


def test_title_defense_lists_every_missing_condition():
    facts = _ready_title_defense([uuid4()])
    facts.deliverables["CO_PO_MAPPING"] = "RETURNED"
    del facts.deliverables["PROPOSAL_DOCUMENT"]
    facts.meetings = {"TITLE_DEFENSE": 1}
    facts.supervisor_recommended = False
    facts.board_assigned = False
    result = evaluate_gate(R, facts)
    assert not result.passed
    assert set(result.blockers) >= {
        "Structured Proposal Document has not been submitted.",
        "CO–PO Mapping is returned, not accepted.",
        "1 of 2 required supervision follow-ups recorded for Title Defense.",
        "The supervisor has not recommended the group for this board.",
        "No evaluation board is assigned.",
    }


def test_forty_percent_rule_per_student():
    good, weak = uuid4(), uuid4()
    facts = _ready_title_defense([good, weak])
    facts.member_names = {weak: "Weak Student (W1)"}
    # weak: 4 of 10 from each evaluator except CO1 from the examiner -> 7.4 of 20
    for co in R.phase("TITLE_DEFENSE").cos:
        facts.marks[(weak, "SUPERVISOR", co.co)] = co.marks * Decimal("0.4")
        facts.marks[(weak, "EXAMINER", co.co)] = co.marks * Decimal("0.4")
    facts.marks[(weak, "EXAMINER", "CO1")] = Decimal("0.6")
    result = evaluate_gate(R, facts)
    assert not result.passed
    assert result.blockers == [
        "Weak Student (W1) has 7.40 of 20; at least 8.00 (40%) is required."
    ]
    standing = {s.student_id: s for s in result.students}
    assert standing[good].passed and not standing[weak].passed


def test_exactly_forty_percent_passes():
    sid = uuid4()
    facts = _ready_title_defense([sid])
    facts.marks = _marks([sid], "TITLE_DEFENSE", Decimal("0.4"), Decimal("0.4"))
    assert evaluate_gate(R, facts).passed


def test_missing_marks_block_the_decision():
    sid = uuid4()
    facts = _ready_title_defense([sid])
    facts.member_names = {sid: "S"}
    del facts.marks[(sid, "EXAMINER", "CO3")]
    assert evaluate_gate(R, facts).blockers == ["Marks are incomplete for S."]


def _ready_pre_defense():
    return GateFacts(
        checkpoint="PRE_DEFENSE",
        member_ids=[uuid4()],
        supervisor_assigned=True,
        deliverables={"THESIS_BOOK": "ACCEPTED", "ENGINEERING_MAPPING": "ACCEPTED"},
        board_assigned=True,
        supervisor_recommended=True,
        readiness_checklist={item: True for item in R.readiness_checklist},
        plagiarism_pct=Decimal("29.99"),
        ai_content_pct=Decimal("24.99"),
    )


def test_pre_defense_passes_under_the_integrity_limits():
    result = evaluate_gate(R, _ready_pre_defense())
    assert result.passed, result.blockers


def test_pre_defense_limits_are_strict():
    facts = _ready_pre_defense()
    facts.plagiarism_pct = Decimal("30")
    facts.ai_content_pct = Decimal("25")
    facts.readiness_checklist["Validated results"] = False
    assert evaluate_gate(R, facts).blockers == [
        "Readiness item not confirmed: Validated results.",
        "Plagiarism is 30%; it must be under 30%.",
        "AI-related content is 25%; it must be under 25%.",
    ]


def test_pre_defense_needs_a_recorded_check():
    facts = _ready_pre_defense()
    facts.readiness_checklist = None
    assert "The Pre-Defense readiness check has not been recorded." in evaluate_gate(
        R, facts
    ).blockers


def test_final_defense_needs_an_external_examiner():
    sid = uuid4()
    facts = GateFacts(
        checkpoint="FINAL_DEFENSE",
        member_ids=[sid],
        supervisor_assigned=True,
        deliverables={"FINAL_PRESENTATION": "ACCEPTED", "FINAL_DEMONSTRATION": "ACCEPTED"},
        board_assigned=True,
        board_has_external=False,
        marks=_marks([sid], "PHASE_II"),
    )
    assert evaluate_gate(R, facts).blockers == ["The board has no external examiner."]
    facts.board_has_external = True
    result = evaluate_gate(R, facts)
    assert result.passed and result.total_marks == 50 and result.pass_mark == 20


def test_failure_routes_follow_the_flowchart():
    assert {c.code: c.on_fail for c in R.checkpoints} == {
        "PROPOSAL": "REVISION",
        "TITLE_DEFENSE": "REVISION",
        "PHASE_I": "MAKE_UP",
        "PRE_DEFENSE": "MAKE_UP",
        "FINAL_DEFENSE": "NEXT_TERM",
    }
