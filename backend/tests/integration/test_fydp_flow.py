"""FYDP end to end: a group goes from proposal to completion through the API, the
gates hold it back where the guidebook says, and its marks reach CO attainment."""

import random
import uuid
from datetime import date
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import (
    Assessment,
    MarksheetMark,
    MarksheetQuestion,
    ResultPublication,
    Student,
    StudentEnrollment,
    StudentMark,
)
from app.modules.assessment.service import MarksheetService
from app.modules.attainment.engine import AttainmentEngine
from app.modules.attainment.models import COAttainmentResult
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    Curriculum,
    Section,
    SectionOffering,
)
from app.modules.fydp.guidebook import GUIDEBOOK_V2_1 as R
from app.modules.iam.models import User
from app.modules.obe.models import (
    COPOMappingEntry,
    COPOMappingSet,
    CourseOutcome,
    ProgramOutcome,
)
from app.modules.org.models import Department, Program
from app.modules.ref_data.models import AssessmentType, CourseCategory
from tests.conftest import TEST_ML_EMAIL, TEST_ORG_ID, TEST_TEACHER_EMAIL

API = "/api/v1/fydp"


async def _scenario(db: AsyncSession) -> dict:
    sfx = uuid.uuid4().hex[:8]
    dept = Department(organization_id=TEST_ORG_ID, name=f"FYDP Dept {sfx}", short_name=f"F{sfx}")
    db.add(dept)
    await db.flush()
    program = Program(
        organization_id=TEST_ORG_ID, department_id=dept.id, title=f"FYDP Program {sfx}",
        acronym=f"FP{sfx}", program_type="UNDERGRADUATE", minimum_duration_semesters=12,
        total_credits=148, study_mode="FULL_TIME",
    )
    db.add(program)
    await db.flush()
    curriculum = Curriculum(
        organization_id=TEST_ORG_ID, program_id=program.id, name=f"FYDP Curriculum {sfx}",
        code=f"FC{sfx}", effective_year=2025,
    )
    category = CourseCategory(organization_id=TEST_ORG_ID, name=f"FYDP Project {sfx}")
    db.add_all([curriculum, category])
    await db.flush()
    course = Course(
        organization_id=TEST_ORG_ID, course_category_id=category.id,
        course_type="THESIS_DEFENSE", code=f"FYDP{sfx}", title="Final Year Design Project",
        credits=6,
    )
    batch = Batch(organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, name=f"B{sfx}")
    terms = [
        AcademicTerm(
            organization_id=TEST_ORG_ID, name=f"Term {sfx}-{i}",
            year=6000 + random.randrange(20000), season=season,
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30), status="ACTIVE",
        )
        for i, season in enumerate(("SPRING", "SUMMER", "FALL"))
    ]
    section = Section(organization_id=TEST_ORG_ID, name=f"S{sfx}")
    db.add_all([course, batch, section, *terms])
    await db.flush()
    offering = SectionOffering(
        organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, batch_id=batch.id,
        course_id=course.id, academic_term_id=terms[0].id, section_id=section.id,
    )
    db.add(offering)
    for n in range(1, 13):
        db.add(ProgramOutcome(
            organization_id=TEST_ORG_ID, program_id=program.id, code=f"PO{n}",
            statement=f"Program outcome {n}", order_index=n,
        ))
    students = [
        Student(
            organization_id=TEST_ORG_ID, student_id_number=f"F{sfx}{i}",
            full_name=f"FYDP Student {i}", program_id=program.id, batch_id=batch.id,
        )
        for i in range(3)
    ]
    db.add_all(students)
    await db.flush()
    for st in students[:2]:
        db.add(StudentEnrollment(
            organization_id=TEST_ORG_ID, student_id=st.id, section_offering_id=offering.id,
        ))
    if (await db.execute(select(AssessmentType).where(
        AssessmentType.organization_id == TEST_ORG_ID, AssessmentType.name == "Project",
    ))).scalar_one_or_none() is None:
        db.add(AssessmentType(organization_id=TEST_ORG_ID, name="Project"))
    await db.commit()

    async def uid(email: str) -> uuid.UUID:
        return (await db.execute(select(User.id).where(User.email == email))).scalar_one()

    return {
        "sfx": sfx, "program_id": program.id, "curriculum_id": curriculum.id, "course_id": course.id,
        "offering_id": offering.id, "terms": [t.id for t in terms],
        "students": [st.id for st in students],
        "teacher_id": await uid(TEST_TEACHER_EMAIL), "ml_id": await uid(TEST_ML_EMAIL),
    }


def _j(resp, code=200):
    assert resp.status_code == code, resp.text
    return resp.json()


async def _accept_deliverables(client, admin, gid, due):
    for phase in R.phases:
        for d in phase.deliverables:
            if d.due != due:
                continue
            row = _j(await client.put(f"{API}/groups/{gid}/deliverables", headers=admin, json={
                "phase": phase.code, "code": d.code, "url": f"https://drive.example.edu/{d.code}",
            }))
            _j(await client.post(f"{API}/deliverables/{row['id']}/review", headers=admin,
                                 json={"status": "ACCEPTED"}))


async def _meetings(client, headers, gid, phase, n):
    items = R.phase(phase).monitoring_checklist
    for i in range(n):
        _j(await client.post(f"{API}/groups/{gid}/meetings", headers=headers, json={
            "phase": phase, "met_on": f"2026-02-0{i + 1}",
            "checklist": [{"item": item, "done": True} for item in items],
        }), 201)


async def _marks(client, headers, attempt_id, role, students, phase, fraction):
    entries = [
        {"student_id": str(sid), "evaluator_role": role, "co_code": co.co,
         "marks": str((co.marks * Decimal(fraction)).quantize(Decimal("0.01")))}
        for sid in students for co in R.phase(phase).cos
    ]
    return await client.put(f"{API}/attempts/{attempt_id}/marks", headers=headers,
                            json={"entries": entries})


async def _board(client, admin, s, checkpoint, members):
    return _j(await client.post(f"{API}/boards", headers=admin, json={
        "program_id": str(s["program_id"]), "checkpoint": checkpoint,
        "name": f"{checkpoint} board", "academic_term_id": str(s["terms"][0]),
        "members": [{"user_id": str(u), "member_role": r} for u, r in members],
    }), 201)


async def _decide(client, admin, attempt_id, decision, code=200, **extra):
    return _j(await client.post(f"{API}/attempts/{attempt_id}/decide", headers=admin,
                                json={"decision": decision, **extra}), code)


async def test_policy_is_guidebook_v2_1(client: AsyncClient, auth_headers):
    policy = _j(await client.get(f"{API}/policy", headers=auth_headers))
    assert policy["version"] == "2.1"
    assert [(p["code"], p["total_marks"], p["pass_mark"]) for p in policy["phases"]] == [
        ("TITLE_DEFENSE", "20", "8.00"), ("PHASE_I", "30", "12.00"), ("PHASE_II", "50", "20.00"),
    ]


async def test_group_journey_from_proposal_to_completion(
    client: AsyncClient, db_session: AsyncSession, auth_headers, teacher_auth_headers,
    ml_auth_headers,
):
    s = await _scenario(db_session)
    admin, teacher, ml = auth_headers, teacher_auth_headers, ml_auth_headers
    members = s["students"][:2]

    # A teacher cannot form groups; the committee (here the super admin) can.
    body = {
        "program_id": str(s["program_id"]), "title": "Flood early-warning sensor network",
        "supervisor_user_id": str(s["teacher_id"]), "academic_term_id": str(s["terms"][0]),
        "student_ids": [str(x) for x in members],
    }
    _j(await client.post(f"{API}/groups", headers=teacher, json=body), 403)
    group = _j(await client.post(f"{API}/groups", headers=admin, json=body), 201)
    gid = group["id"]
    assert group["stage"] == "PROPOSAL"
    assert "Proposal Approval Form has not been submitted." in group["gate"]["blockers"]

    # A student can be in only one active group.
    clash = await client.post(f"{API}/groups", headers=admin, json={
        **body, "title": "Another", "student_ids": [str(members[0])],
    })
    assert clash.status_code == 409

    # The supervisor sees the group; the module leader (no role in it) does not.
    _j(await client.get(f"{API}/groups/{gid}", headers=teacher))
    _j(await client.get(f"{API}/groups/{gid}", headers=ml), 404)

    # ── Proposal ──
    _j(await client.post(f"{API}/attempts/{group['current_attempt_id']}/decide", headers=admin,
                         json={"decision": "APPROVE"}), 409)
    await _accept_deliverables(client, admin, gid, "PROPOSAL")
    decision = await _decide(client, admin, group["current_attempt_id"], "APPROVE")
    assert decision["stage"] == "TITLE_DEFENSE"
    td = decision["next_attempt"]
    assert td["academic_term_id"] == str(s["terms"][0])  # same phase, same term

    # ── Title Defense ──
    board = await _board(client, admin, s, "TITLE_DEFENSE",
                         [(s["ml_id"], "INTERNAL_EVALUATOR")])
    _j(await client.patch(f"{API}/attempts/{td['id']}", headers=admin, json={
        "board_id": board["id"], "section_offering_id": str(s["offering_id"]),
    }))
    await _accept_deliverables(client, admin, gid, "TITLE_DEFENSE")
    await _meetings(client, teacher, gid, "TITLE_DEFENSE", 2)
    _j(await client.post(f"{API}/attempts/{td['id']}/recommend", headers=teacher))

    # Each evaluator enters only their own column.
    assert (await _marks(client, teacher, td["id"], "EXAMINER", members, "TITLE_DEFENSE",
                         "0.5")).status_code == 403
    assert (await _marks(client, ml, td["id"], "SUPERVISOR", members, "TITLE_DEFENSE",
                         "0.5")).status_code == 403
    over = await client.put(f"{API}/attempts/{td['id']}/marks", headers=teacher, json={
        "entries": [{"student_id": str(members[0]), "evaluator_role": "SUPERVISOR",
                     "co_code": "CO1", "marks": "3.5"}],
    })
    assert over.status_code == 422
    _j(await _marks(client, teacher, td["id"], "SUPERVISOR", members, "TITLE_DEFENSE", "0.8"))
    _j(await _marks(client, ml, td["id"], "EXAMINER", members[:1], "TITLE_DEFENSE", "0.7"))
    # The second student does poorly with the examiner: 8 + 2 = 10 of 20 passes ...
    _j(await _marks(client, ml, td["id"], "EXAMINER", members[1:], "TITLE_DEFENSE", "0.2"))
    gate = _j(await client.get(f"{API}/attempts/{td['id']}/gate", headers=teacher))
    assert gate["passed"], gate["blockers"]
    # ... until the supervisor revises down: 3 + 2 = 5 of 20 is under 40%.
    _j(await _marks(client, teacher, td["id"], "SUPERVISOR", members[1:], "TITLE_DEFENSE",
                    "0.3"))
    gate = _j(await client.get(f"{API}/attempts/{td['id']}/gate", headers=teacher))
    assert not gate["passed"]
    assert gate["blockers"] == [
        f"FYDP Student 1 (F{s['sfx']}1) has 5.00 of 20; at least 8.00 (40%) is required."
    ]
    _j(await client.post(f"{API}/attempts/{td['id']}/decide", headers=admin,
                         json={"decision": "APPROVE"}), 409)

    # The board sends the group back for revision: a second attempt, same board.
    decision = await _decide(client, admin, td["id"], "REJECT", note="Rework the scope.")
    assert decision["attempt"]["outcome"] == "REVISION"
    td2 = decision["next_attempt"]
    assert (td2["attempt_no"], td2["board_id"]) == (2, board["id"])
    assert decision["stage"] == "TITLE_DEFENSE"
    # Decided marks are locked.
    assert (await _marks(client, teacher, td["id"], "SUPERVISOR", members, "TITLE_DEFENSE",
                         "1")).status_code == 409

    _j(await client.post(f"{API}/attempts/{td2['id']}/recommend", headers=teacher))
    _j(await _marks(client, teacher, td2["id"], "SUPERVISOR", members, "TITLE_DEFENSE", "0.8"))
    _j(await _marks(client, ml, td2["id"], "EXAMINER", members, "TITLE_DEFENSE", "0.6"))
    # Marks are each student's own: the examiner rates the second student lower.
    _j(await _marks(client, ml, td2["id"], "EXAMINER", members[1:], "TITLE_DEFENSE", "0.4"))
    decision = await _decide(client, admin, td2["id"], "APPROVE",
                             next_academic_term_id=str(s["terms"][1]))
    assert decision["stage"] == "PHASE_I"
    p1 = decision["next_attempt"]
    assert p1["academic_term_id"] == str(s["terms"][1])
    assert p1["section_offering_id"] is None  # a new term needs its own offering

    # ── Title Defense marks reach CO attainment ──
    compiled = await client.post(f"{API}/offerings/{s['offering_id']}/compile", headers=admin)
    assert compiled.status_code == 409 and "has no CO1, CO2, CO3" in compiled.text
    applied = _j(await client.post(f"{API}/apply-outcomes", headers=admin, json={
        "curriculum_id": str(s["curriculum_id"]), "course_id": str(s["course_id"]),
    }))
    assert applied["cos_created"] == [f"CO{n}" for n in range(1, 13)]
    assert applied["po_mappings"] == 12
    assert not [m for m in applied["missing_reference"] if "program outcome" in m]
    again = _j(await client.post(f"{API}/apply-outcomes", headers=admin, json={
        "curriculum_id": str(s["curriculum_id"]), "course_id": str(s["course_id"]),
    }))
    assert again["cos_created"] == [] and again["po_mappings"] == 0

    report = _j(await client.post(f"{API}/offerings/{s['offering_id']}/compile", headers=admin))
    assert report["assessments_written"] == 3
    assert report["marksheet_columns_written"] == 6  # 3 COs × supervisor and examiner
    assert report["students_compiled"] == 2
    assert report["members_not_enrolled"] == [] and report["enrolled_without_fydp_marks"] == []

    assessments = (await db_session.execute(
        select(Assessment).where(Assessment.section_offering_id == s["offering_id"])
    )).scalars().all()
    by_name = {a.name: a for a in assessments}
    co1 = by_name["FYDP Title Defense · CO1"]
    assert (co1.total_marks, co1.status) == (Decimal("6.00"), "LOCKED")
    co1_marks = sorted(
        m.marks_obtained for m in (await db_session.execute(
            select(StudentMark).where(StudentMark.assessment_id == co1.id)
        )).scalars()
    )
    assert co1_marks == [Decimal("3.60"), Decimal("4.20")]  # 3×0.8 + 3×0.4, 3×0.8 + 3×0.6

    # The marksheet holds every student's own marks, one column per CO and evaluator.
    columns = (await db_session.execute(
        select(MarksheetQuestion)
        .where(MarksheetQuestion.section_offering_id == s["offering_id"])
        .order_by(MarksheetQuestion.order_index)
    )).scalars().all()
    assert [(q.label, q.max_marks) for q in columns] == [
        ("Title Defense · CO1 · Supervisor", Decimal("3.00")),
        ("Title Defense · CO1 · Examiner", Decimal("3.00")),
        ("Title Defense · CO2 · Supervisor", Decimal("2.00")),
        ("Title Defense · CO2 · Examiner", Decimal("2.00")),
        ("Title Defense · CO3 · Supervisor", Decimal("5.00")),
        ("Title Defense · CO3 · Examiner", Decimal("5.00")),
    ]
    enrollment_of = {
        e.id: e.student_id for e in (await db_session.execute(
            select(StudentEnrollment).where(
                StudentEnrollment.section_offering_id == s["offering_id"]
            )
        )).scalars()
    }
    examiner_co1 = {
        enrollment_of[m.student_enrollment_id]: m.marks_obtained
        for m in (await db_session.execute(
            select(MarksheetMark).where(MarksheetMark.question_id == columns[1].id)
        )).scalars()
    }
    assert examiner_co1 == {members[0]: Decimal("1.80"), members[1]: Decimal("1.20")}

    # The course marksheet shows them read-only: they change on the FYDP page only.
    grid = _j(await client.get(f"/api/v1/marksheets/{s['offering_id']}/grid", headers=admin,
                               params={"exam_type": "FINAL"}))
    assert grid["from_fydp"] is True
    enrollment_id = next(e for e, sid in enrollment_of.items() if sid == members[1])
    edit = await client.patch(f"/api/v1/marksheets/{s['offering_id']}/marks", headers=admin, json={
        "question_id": str(columns[1].id), "student_enrollment_id": str(enrollment_id),
        "marks_obtained": "3",
    })
    assert edit.status_code == 409 and "FYDP" in edit.text
    reshape = await client.put(f"/api/v1/marksheets/{s['offering_id']}/questions", headers=admin,
                               params={"exam_type": "FINAL"}, json={"questions": []})
    assert reshape.status_code == 409 and "FYDP" in reshape.text

    # Compiling again replaces, it does not duplicate.
    _j(await client.post(f"{API}/offerings/{s['offering_id']}/compile", headers=admin))
    count = len((await db_session.execute(
        select(Assessment.id).where(Assessment.section_offering_id == s["offering_id"])
    )).all())
    assert count == 3
    count = len((await db_session.execute(
        select(MarksheetQuestion.id)
        .where(MarksheetQuestion.section_offering_id == s["offering_id"])
    )).all())
    assert count == 6

    await AttainmentEngine(db_session).compute_for_section_offering(
        s["offering_id"], TEST_ORG_ID
    )
    await db_session.commit()
    co_codes = {
        c.id: c.code for c in (await db_session.execute(
            select(CourseOutcome).where(CourseOutcome.course_id == s["course_id"])
        )).scalars()
    }
    results = {
        co_codes[r.course_outcome_id]: r.average_attainment_pct
        for r in (await db_session.execute(
            select(COAttainmentResult).where(
                COAttainmentResult.section_offering_id == s["offering_id"]
            )
        )).scalars()
    }
    assert results == {"CO1": Decimal("65.00"), "CO2": Decimal("65.00"), "CO3": Decimal("65.00")}

    # Once published, each student's own result shows their own CO and PO attainment.
    publication = (await db_session.execute(
        select(ResultPublication).where(
            ResultPublication.section_offering_id == s["offering_id"]
        )
    )).scalar_one()
    publication.status = "PUBLISHED"
    await db_session.commit()
    marksheets = MarksheetService(db_session)
    for sid, pct in ((members[0], 70.0), (members[1], 60.0)):
        (course,) = await marksheets.get_results_for_student(sid, TEST_ORG_ID)
        assert {r["co_code"]: r["attainment_percentage"] for r in course["co_results"]} == {
            "CO1": pct, "CO2": pct, "CO3": pct,
        }
        assert {r["po_code"]: r["attainment_percentage"] for r in course["po_results"]} == {
            "PO1": pct, "PO2": pct, "PO4": pct,
        }
    publication.status = "DRAFT"
    await db_session.commit()

    # ── Phase-I ──
    p1_board = await _board(client, admin, s, "PHASE_I", [(s["ml_id"], "CHAIR")])
    _j(await client.patch(f"{API}/attempts/{p1['id']}", headers=admin,
                          json={"board_id": p1_board["id"]}))
    await _accept_deliverables(client, admin, gid, "PHASE_I")
    await _meetings(client, teacher, gid, "PHASE_I", 2)
    _j(await _marks(client, teacher, p1["id"], "SUPERVISOR", members, "PHASE_I", "0.7"))
    _j(await _marks(client, ml, p1["id"], "EXAMINER", members, "PHASE_I", "0.6"))
    decision = await _decide(client, admin, p1["id"], "APPROVE",
                             next_academic_term_id=str(s["terms"][2]))
    assert decision["stage"] == "PRE_DEFENSE"
    pre = decision["next_attempt"]

    # ── Pre-Defense: the readiness gate ──
    pre_board = await _board(client, admin, s, "PRE_DEFENSE", [(s["ml_id"], "CHAIR")])
    _j(await client.patch(f"{API}/attempts/{pre['id']}", headers=admin,
                          json={"board_id": pre_board["id"]}))
    await _accept_deliverables(client, admin, gid, "PRE_DEFENSE")
    _j(await client.post(f"{API}/attempts/{pre['id']}/recommend", headers=teacher))
    # The supervisor is not on the Pre-Defense board.
    _j(await client.put(f"{API}/attempts/{pre['id']}/readiness", headers=teacher,
                        json={"checklist": {}}), 403)
    everything = {item: True for item in R.readiness_checklist}
    _j(await client.put(f"{API}/attempts/{pre['id']}/readiness", headers=ml, json={
        "checklist": everything, "plagiarism_pct": "31", "ai_content_pct": "10",
        "report_url": "https://turnitin.example.edu/r/1",
    }))
    gate = _j(await client.get(f"{API}/attempts/{pre['id']}/gate", headers=admin))
    assert gate["blockers"] == ["Plagiarism is 31.00%; it must be under 30%."]
    decision = await _decide(client, admin, pre["id"], "REJECT")
    assert decision["attempt"]["outcome"] == "MAKE_UP"
    pre2 = decision["next_attempt"]
    _j(await client.post(f"{API}/attempts/{pre2['id']}/recommend", headers=teacher))
    _j(await client.put(f"{API}/attempts/{pre2['id']}/readiness", headers=ml, json={
        "checklist": everything, "plagiarism_pct": "18", "ai_content_pct": "9",
    }))
    decision = await _decide(client, admin, pre2["id"], "APPROVE")
    assert decision["stage"] == "FINAL_DEFENSE"
    final = decision["next_attempt"]
    assert final["academic_term_id"] == str(s["terms"][2])

    # ── Final Defense: the external examiner gives the examiner marks ──
    final_board = await _board(client, admin, s, "FINAL_DEFENSE",
                               [(s["ml_id"], "INTERNAL_EVALUATOR")])
    _j(await client.patch(f"{API}/attempts/{final['id']}", headers=admin,
                          json={"board_id": final_board["id"]}))
    await _accept_deliverables(client, admin, gid, "FINAL_DEFENSE")
    _j(await _marks(client, teacher, final["id"], "SUPERVISOR", members, "PHASE_II", "0.9"))
    # An internal evaluator cannot give Phase-II examiner marks.
    assert (await _marks(client, ml, final["id"], "EXAMINER", members, "PHASE_II",
                         "0.8")).status_code == 403
    _j(await client.put(f"{API}/boards/{final_board['id']}/members", headers=admin, json={
        "members": [{"user_id": str(s["ml_id"]), "member_role": "EXTERNAL_EXAMINER"}],
    }))
    _j(await _marks(client, ml, final["id"], "EXAMINER", members, "PHASE_II", "0.8"))
    decision = await _decide(client, admin, final["id"], "APPROVE")
    assert decision["stage"] == "COMPLETED" and decision["next_attempt"] is None

    detail = _j(await client.get(f"{API}/groups/{gid}", headers=admin))
    assert detail["stage"] == "COMPLETED" and detail["gate"] is None
    totals = {
        (p["phase"], p["student_id"]): Decimal(p["total"]) for p in detail["phase_marks"]
    }
    assert totals[("TITLE_DEFENSE", str(members[0]))] == Decimal("14.00")
    assert totals[("PHASE_II", str(members[0]))] == Decimal("42.50")
    assert [a["checkpoint"] for a in detail["attempts"]] == [
        "PROPOSAL", "TITLE_DEFENSE", "TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE",
        "PRE_DEFENSE", "FINAL_DEFENSE",
    ]


async def test_compile_refuses_an_offering_with_other_assessments(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _scenario(db_session)
    other_type = (await db_session.execute(select(AssessmentType).where(
        AssessmentType.organization_id == TEST_ORG_ID, AssessmentType.name == "Project",
    ))).scalar_one()
    db_session.add(Assessment(
        organization_id=TEST_ORG_ID, section_offering_id=s["offering_id"],
        assessment_type_id=other_type.id, name="Quiz 1", total_marks=10,
        weightage_percent=100,
    ))
    await db_session.commit()
    resp = await client.post(f"{API}/offerings/{s['offering_id']}/compile", headers=auth_headers)
    assert resp.status_code == 409 and "Quiz 1" in resp.text


async def test_compile_refuses_an_offering_with_marksheet_questions(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _scenario(db_session)
    db_session.add(MarksheetQuestion(
        organization_id=TEST_ORG_ID, section_offering_id=s["offering_id"], exam_type="MID",
        label="Q1a", max_marks=5, order_index=1,
    ))
    await db_session.commit()
    resp = await client.post(f"{API}/offerings/{s['offering_id']}/compile", headers=auth_headers)
    assert resp.status_code == 409 and "Q1a" in resp.text


async def test_student_sees_own_group_and_submits_links(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _scenario(db_session)
    group = _j(await client.post(f"{API}/groups", headers=auth_headers, json={
        "program_id": str(s["program_id"]), "title": "Campus energy dashboard",
        "student_ids": [str(s["students"][2])],
    }), 201)

    email = f"fydp-student-{uuid.uuid4().hex[:8]}@student.example.edu"
    login = await _student_login(client, db_session, auth_headers, s["students"][2], email)
    mine = _j(await client.get(f"{API}/me", headers=login))
    assert mine["id"] == group["id"] and mine["can_manage"] is False
    row = _j(await client.put(f"{API}/me/deliverables", headers=login, json={
        "phase": "TITLE_DEFENSE", "code": "PROPOSAL_APPROVAL_FORM",
        "url": "https://drive.example.edu/form",
    }))
    assert row["status"] == "SUBMITTED"
    bad = await client.put(f"{API}/me/deliverables", headers=login, json={
        "phase": "TITLE_DEFENSE", "code": "THESIS_BOOK", "url": "https://drive.example.edu/x",
    })
    assert bad.status_code == 422
    # Students have no staff access.
    assert (await client.get(f"{API}/groups", headers=login)).status_code == 403


async def _student_login(client, db, admin, student_id, email) -> dict:
    from app.core.security import hash_password
    from app.modules.iam.models import PasswordCredential, Role, UserRoleAssignment

    role = (await db.execute(select(Role).where(
        Role.organization_id == TEST_ORG_ID, Role.name == "Student",
    ))).scalar_one()
    user = User(organization_id=TEST_ORG_ID, email=email, full_name="FYDP Student",
                employee_id=f"S{uuid.uuid4().hex[:8]}", status="ACTIVE",
                linked_student_id=student_id)
    db.add(user)
    await db.flush()
    db.add(PasswordCredential(user_id=user.id, hashed_password=hash_password("Student@123"),
                              must_change_password=False))
    db.add(UserRoleAssignment(user_id=user.id, role_id=role.id, scope_type="GLOBAL"))
    await db.commit()
    resp = await client.post("/api/v1/auth/login",
                             json={"email": email, "password": "Student@123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def test_lookups_list_fydp_courses_offerings_and_terms(
    client: AsyncClient, db_session: AsyncSession, auth_headers, teacher_auth_headers,
):
    s = await _scenario(db_session)
    offerings = _j(await client.get(f"{API}/lookup/offerings", headers=auth_headers, params={
        "academic_term_id": str(s["terms"][0]),
    }))
    mine = [o for o in offerings if o["id"] == str(s["offering_id"])]
    assert len(mine) == 1 and mine[0]["enrolled"] == 2
    assert mine[0]["label"].startswith(f"FYDP{s['sfx']} · Section S{s['sfx']} · ")
    courses = _j(await client.get(f"{API}/lookup/courses", headers=auth_headers))
    assert any(
        c["course_id"] == str(s["course_id"]) and c["curriculum_id"] == str(s["curriculum_id"])
        for c in courses
    )
    # The picker lists the most recent terms first.
    newest = AcademicTerm(
        organization_id=TEST_ORG_ID, name=f"Newest {s['sfx']}", year=26000 + random.randrange(5000),
        season="FALL", start_date=date(2999, 1, 1), end_date=date(2999, 4, 30),
    )
    db_session.add(newest)
    await db_session.commit()
    terms = _j(await client.get(f"{API}/lookup/terms", headers=teacher_auth_headers))
    assert terms[0]["id"] == str(newest.id)
    # Pickers that expose rosters are for the committee only.
    for path in ("courses", "offerings", "staff", "students"):
        resp = await client.get(f"{API}/lookup/{path}", headers=teacher_auth_headers)
        assert resp.status_code == 403, path


async def test_a_student_sees_only_their_own_marks(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _scenario(db_session)
    me, mate = s["students"][2], s["students"][1]
    admin = auth_headers
    group = _j(await client.post(f"{API}/groups", headers=admin, json={
        "program_id": str(s["program_id"]), "title": "Smart irrigation scheduler",
        "supervisor_user_id": str(s["teacher_id"]), "student_ids": [str(me), str(mate)],
    }), 201)
    await _accept_deliverables(client, admin, group["id"], "PROPOSAL")
    td = (await _decide(client, admin, group["current_attempt_id"], "APPROVE"))["next_attempt"]
    _j(await _marks(client, admin, td["id"], "SUPERVISOR", [me], "TITLE_DEFENSE", "0.8"))
    _j(await _marks(client, admin, td["id"], "EXAMINER", [me], "TITLE_DEFENSE", "0.8"))
    _j(await _marks(client, admin, td["id"], "SUPERVISOR", [mate], "TITLE_DEFENSE", "0.1"))
    _j(await _marks(client, admin, td["id"], "EXAMINER", [mate], "TITLE_DEFENSE", "0.1"))
    staff_view = _j(await client.get(f"{API}/groups/{group['id']}", headers=admin))
    assert any(f"F{s['sfx']}1" in b for b in staff_view["gate"]["blockers"])

    login = await _student_login(
        client, db_session, admin, me, f"fydp-own-{uuid.uuid4().hex[:8]}@student.example.edu"
    )
    mine = _j(await client.get(f"{API}/me", headers=login))
    assert not any(f"F{s['sfx']}1" in b for b in mine["gate"]["blockers"])
    assert ("Marks for other members of the group are incomplete or under the pass mark."
            in mine["gate"]["blockers"])
    assert [x["student_id"] for x in mine["gate"]["students"]] == [str(me)]

    await _decide(client, admin, td["id"], "REJECT")
    mine = _j(await client.get(f"{API}/me", headers=login))
    assert {p["student_id"] for p in mine["phase_marks"]} == {str(me)}
    assert Decimal(mine["phase_marks"][0]["total"]) == Decimal("16.00")


async def test_apply_outcomes_keeps_the_course_s_own_co_po_mapping(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    """A CO the department already mapped keeps its mapping; the difference is reported."""
    s = await _scenario(db_session)
    po5 = (await db_session.execute(select(ProgramOutcome.id).where(
        ProgramOutcome.program_id == s["program_id"], ProgramOutcome.code == "PO5",
    ))).scalar_one()
    co1 = CourseOutcome(
        organization_id=TEST_ORG_ID, curriculum_id=s["curriculum_id"], course_id=s["course_id"],
        code="CO1", statement="Department wording of CO1",
    )
    mapping_set = COPOMappingSet(
        organization_id=TEST_ORG_ID, curriculum_id=s["curriculum_id"], course_id=s["course_id"],
    )
    db_session.add_all([co1, mapping_set])
    await db_session.flush()
    db_session.add(COPOMappingEntry(
        mapping_set_id=mapping_set.id, course_outcome_id=co1.id, program_outcome_id=po5,
        weight=3,
    ))
    await db_session.commit()

    report = _j(await client.post(f"{API}/apply-outcomes", headers=auth_headers, json={
        "curriculum_id": str(s["curriculum_id"]), "course_id": str(s["course_id"]),
    }))
    assert report["cos_existing"] == ["CO1"]
    assert report["po_kept"] == [
        "CO1 is mapped to PO5 in the course; the guidebook maps it to PO1. "
        "The course's mapping was kept."
    ]
    assert report["po_mappings"] == 11  # CO2–CO12
    mapped = (await db_session.execute(
        select(ProgramOutcome.code)
        .join(COPOMappingEntry, COPOMappingEntry.program_outcome_id == ProgramOutcome.id)
        .where(COPOMappingEntry.course_outcome_id == co1.id)
    )).scalars().all()
    assert mapped == ["PO5"]
