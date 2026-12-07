"""The coordinators' CQI page: gaps from marksheet results, scope, waivers, plans.

Marks entered in the app live in the marksheet. Publishing a section's results must
open CQI gaps from those marks, as it does for locked assessments; coordinators see
the gaps with course, section, teacher and outcome names, can waive or reopen them,
and a gap counts as addressed once a teacher accepts an improvement-plan action for it.
"""

import uuid
from datetime import date
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import (
    MarksheetMark,
    MarksheetQuestion,
    Student,
    StudentEnrollment,
)
from app.modules.attainment.engine import AttainmentEngine
from app.modules.attainment.models import COAttainmentResult
from app.modules.audit.models import AuditLog
from app.modules.cqi.models import COAttainmentGap, POAttainmentGap
from app.modules.cqi.scope import GapScope, scope_for
from app.modules.cqi.service import CQIGapService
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
from app.modules.iam.schemas import PermissionManifestResponse
from app.modules.improvement.models import ImprovementPlan
from app.modules.obe.models import (
    COPOMappingEntry,
    COPOMappingSet,
    CourseOutcome,
    ProgramOutcome,
)
from app.modules.org.models import Department, Program
from app.modules.ref_data.models import CourseCategory
from tests.conftest import TEST_ORG_ID, TEST_TEACHER_EMAIL

# Section A: both students 8/10 on CO1, 2/10 on CO2. Section B: 8/10 and 6/10.
# With the 50% threshold, A misses CO2 (no student reaches 50%); B attains both.
# PO2 (from CO2) is then 0% in A and 100% in B: a mean of 50%, not above the 50% bar.
MARKS = {"A": {"CO1": 8, "CO2": 2}, "B": {"CO1": 8, "CO2": 6}}


async def _program(db: AsyncSession, taught_by: uuid.UUID | None = None) -> dict:
    """A program with one course (CO1→PO1, CO2→PO2) and sections A and B, marks entered."""
    sfx = uuid.uuid4().hex[:8]
    dept = Department(organization_id=TEST_ORG_ID, name=f"CQI Dept {sfx}", short_name=f"Q{sfx}")
    db.add(dept)
    await db.flush()
    program = Program(
        organization_id=TEST_ORG_ID, department_id=dept.id, title=f"CQI Program {sfx}",
        acronym=f"Q{sfx}", program_type="UNDERGRADUATE", minimum_duration_semesters=8,
        total_credits=148, study_mode="FULL_TIME",
    )
    db.add(program)
    await db.flush()
    curriculum = Curriculum(
        organization_id=TEST_ORG_ID, program_id=program.id, name=f"CQI Curriculum {sfx}",
        code=f"QC{sfx}", effective_year=2026, threshold_co_score_pct=Decimal("50.00"),
    )
    category = CourseCategory(organization_id=TEST_ORG_ID, name=f"CQI Theory {sfx}")
    db.add_all([curriculum, category])
    await db.flush()
    course = Course(
        organization_id=TEST_ORG_ID, course_category_id=category.id, course_type="THEORY",
        code=f"CQ{sfx}", title="Data Structures", credits=3,
    )
    batch = Batch(organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, name=f"B{sfx}")
    term = AcademicTerm(
        organization_id=TEST_ORG_ID, name=f"Term {sfx}", year=5000 + int(sfx[:4], 16) % 3000,
        season="SPRING", start_date=date(2026, 1, 10), end_date=date(2026, 5, 20),
        status="COMPLETED",
    )
    db.add_all([course, batch, term])
    await db.flush()
    mapping_set = COPOMappingSet(
        organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, course_id=course.id,
    )
    db.add(mapping_set)
    await db.flush()
    cos: dict[str, uuid.UUID] = {}
    pos: dict[str, uuid.UUID] = {}
    for n in (1, 2):
        po = ProgramOutcome(
            organization_id=TEST_ORG_ID, program_id=program.id, code=f"PO{n}",
            statement=f"Program outcome {n}", order_index=n,
        )
        co = CourseOutcome(
            organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, course_id=course.id,
            code=f"CO{n}", statement=f"Course outcome {n}",
        )
        db.add_all([po, co])
        await db.flush()
        db.add(COPOMappingEntry(
            mapping_set_id=mapping_set.id, course_outcome_id=co.id, program_outcome_id=po.id,
            weight=3,
        ))
        cos[co.code], pos[po.code] = co.id, po.id

    offerings: dict[str, uuid.UUID] = {}
    for name, per_co in MARKS.items():
        section = Section(organization_id=TEST_ORG_ID, name=f"{name}{sfx}")
        db.add(section)
        await db.flush()
        offering = SectionOffering(
            organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, batch_id=batch.id,
            course_id=course.id, academic_term_id=term.id, section_id=section.id,
        )
        db.add(offering)
        await db.flush()
        offerings[name] = offering.id
        if taught_by is not None and name == "A":
            db.add(FacultyAssignment(
                section_offering_id=offering.id, user_id=taught_by,
                role_in_course="SECTION_TEACHER",
            ))
        questions = {}
        for i, code in enumerate(("CO1", "CO2"), 1):
            q = MarksheetQuestion(
                organization_id=TEST_ORG_ID, section_offering_id=offering.id, exam_type="FINAL",
                label=f"Q{i}", max_marks=Decimal("10"), course_outcome_id=cos[code],
                order_index=i,
            )
            db.add(q)
            questions[code] = q
        await db.flush()
        for k in range(2):
            student = Student(
                organization_id=TEST_ORG_ID, student_id_number=f"Q{sfx}{name}{k}",
                full_name=f"Student {name}{k}", program_id=program.id, batch_id=batch.id,
            )
            db.add(student)
            await db.flush()
            enrollment = StudentEnrollment(
                organization_id=TEST_ORG_ID, student_id=student.id,
                section_offering_id=offering.id,
            )
            db.add(enrollment)
            await db.flush()
            for code, q in questions.items():
                db.add(MarksheetMark(
                    organization_id=TEST_ORG_ID, question_id=q.id,
                    student_enrollment_id=enrollment.id, marks_obtained=Decimal(per_co[code]),
                ))
    await db.commit()
    return {
        "program_id": program.id, "term_id": term.id, "course_code": course.code,
        "offerings": offerings, "cos": cos, "pos": pos,
    }


async def _publish(db: AsyncSession, s: dict) -> None:
    """What publishing a section's results runs."""
    engine = AttainmentEngine(db)
    for offering_id in s["offerings"].values():
        await engine.compute_for_section_offering(offering_id, TEST_ORG_ID)
    await db.commit()


async def _teacher_id(db: AsyncSession) -> uuid.UUID:
    return await db.scalar(select(User.id).where(User.email == TEST_TEACHER_EMAIL))


async def _co_gaps(db: AsyncSession, offering_id: uuid.UUID) -> list[COAttainmentGap]:
    return list((await db.execute(
        select(COAttainmentGap)
        .where(COAttainmentGap.section_offering_id == offering_id)
        .execution_options(populate_existing=True)
    )).scalars().all())


def _plan(s: dict, decisions: dict | None = None) -> ImprovementPlan:
    intervention = {
        "id": "d1-i1", "action": "Add two worked examples on CO2 before the final",
        "kind": "teaching", "effort": "low", "success_measure": "CO2 share at least 50%",
    }
    return ImprovementPlan(
        organization_id=TEST_ORG_ID, section_offering_id=s["offerings"]["A"],
        course_id=s["course_id"], summary="CO2 was missed by every student.",
        diagnoses=[{
            "id": "d1", "co": "CO2", "problem": "Nobody reached half marks on CO2.",
            "likely_cause": "Too little practice.", "confidence": 0.7, "evidence": [],
            "supported": True, "interventions": [intervention],
        }],
        steps=[], decisions=decisions or {}, provider="local", model="test-model",
        prompt_version="improve-v1",
    )


async def _with_course(db: AsyncSession, s: dict) -> dict:
    offering = await db.get(SectionOffering, s["offerings"]["A"])
    return {**s, "course_id": offering.course_id}


# ── gap detection from the marksheet ─────────────────────────────────────────

async def test_publishing_marksheet_results_opens_gaps(db_session: AsyncSession):
    s = await _program(db_session)
    await _publish(db_session, s)

    a, b = s["offerings"]["A"], s["offerings"]["B"]
    stored = (await db_session.execute(
        select(COAttainmentResult).where(COAttainmentResult.section_offering_id == a)
    )).scalars().all()
    assert {r.course_outcome_id: r.is_attained for r in stored} == {
        s["cos"]["CO1"]: True, s["cos"]["CO2"]: False,
    }

    (gap,) = await _co_gaps(db_session, a)
    assert gap.course_outcome_id == s["cos"]["CO2"]
    assert gap.status == "OPEN"
    assert (gap.students_above_threshold, gap.total_students) == (0, 2)
    assert gap.attainment_pct == Decimal("0.00")
    assert gap.average_score_pct == Decimal("20.00")
    assert await _co_gaps(db_session, b) == []

    (po_gap,) = (await db_session.execute(
        select(POAttainmentGap).where(POAttainmentGap.program_id == s["program_id"])
    )).scalars().all()
    assert po_gap.program_outcome_id == s["pos"]["PO2"]
    assert po_gap.aggregate_attainment_pct == Decimal("50.00")
    assert (po_gap.contributing_offering_count, po_gap.attained_offering_count) == (2, 1)


async def test_recomputing_is_idempotent(db_session: AsyncSession):
    s = await _program(db_session)
    await _publish(db_session, s)
    await _publish(db_session, s)
    assert len(await _co_gaps(db_session, s["offerings"]["A"])) == 1


# ── the page's API ───────────────────────────────────────────────────────────

async def test_gap_lists_name_course_section_teacher_and_outcome(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _program(db_session, taught_by=await _teacher_id(db_session))
    await _publish(db_session, s)
    params = {"program_id": str(s["program_id"]), "academic_term_id": str(s["term_id"])}

    resp = await client.get("/api/v1/cqi/gaps/co", headers=auth_headers, params=params)
    assert resp.status_code == 200, resp.text
    (gap,) = resp.json()
    assert gap["course_code"] == s["course_code"]
    assert gap["course_title"] == "Data Structures"
    assert gap["section_name"].startswith("A")
    assert gap["co_code"] == "CO2"
    assert gap["co_statement"] == "Course outcome 2"
    assert gap["teachers"] == ["Test Teacher"]
    assert gap["term_name"].startswith("Term ")
    assert gap["program_acronym"].startswith("Q")
    assert gap["plan"] is None

    resp = await client.get("/api/v1/cqi/gaps/po", headers=auth_headers, params=params)
    (po_gap,) = resp.json()
    assert (po_gap["po_code"], po_gap["po_statement"]) == ("PO2", "Program outcome 2")

    resp = await client.get("/api/v1/cqi/summary", headers=auth_headers, params=params)
    assert resp.json()["co_gaps"]["open"] == 1
    assert resp.json()["po_gaps"]["open"] == 1

    resp = await client.get("/api/v1/cqi/filters", headers=auth_headers)
    body = resp.json()
    assert str(s["program_id"]) in {p["id"] for p in body["programs"]}
    assert str(s["term_id"]) in {t["id"] for t in body["terms"]}
    assert body["can_waive"] is True


async def test_po_gap_lists_its_sections_weakest_first(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _program(db_session)
    await _publish(db_session, s)
    (po_gap,) = (await client.get(
        "/api/v1/cqi/gaps/po", headers=auth_headers, params={"program_id": str(s["program_id"])}
    )).json()

    resp = await client.get(f"/api/v1/cqi/gaps/po/{po_gap['id']}/sections", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert [r["section_offering_id"] for r in rows] == [
        str(s["offerings"]["A"]), str(s["offerings"]["B"]),
    ]
    assert [(Decimal(r["attainment_pct"]), r["is_attained"], r["open_co_gaps"]) for r in rows] == [
        (Decimal("0.00"), False, 1), (Decimal("100.00"), True, 0),
    ]


# ── who sees what ────────────────────────────────────────────────────────────

async def test_teacher_sees_only_own_sections_and_no_program_gaps(
    client: AsyncClient, db_session: AsyncSession, teacher_auth_headers,
):
    mine = await _program(db_session, taught_by=await _teacher_id(db_session))
    other = await _program(db_session)
    await _publish(db_session, mine)
    await _publish(db_session, other)

    resp = await client.get("/api/v1/cqi/gaps/co", headers=teacher_auth_headers)
    assert resp.status_code == 200, resp.text
    seen = {g["section_offering_id"] for g in resp.json()}
    assert str(mine["offerings"]["A"]) in seen
    assert str(other["offerings"]["A"]) not in seen

    resp = await client.get(
        f"/api/v1/cqi/section-offerings/{other['offerings']['A']}/gaps",
        headers=teacher_auth_headers,
    )
    assert resp.json() == []

    assert (await client.get("/api/v1/cqi/gaps/po", headers=teacher_auth_headers)).json() == []
    po_gap_id = await db_session.scalar(
        select(POAttainmentGap.id).where(POAttainmentGap.program_id == mine["program_id"])
    )
    resp = await client.get(
        f"/api/v1/cqi/gaps/po/{po_gap_id}/sections", headers=teacher_auth_headers
    )
    assert resp.status_code == 404
    body = (await client.get("/api/v1/cqi/filters", headers=teacher_auth_headers)).json()
    assert body["can_waive"] is False


async def test_coordinator_sees_only_assigned_programs(db_session: AsyncSession):
    s = await _program(db_session)
    other = await _program(db_session)
    await _publish(db_session, s)
    await _publish(db_session, other)

    service = CQIGapService(db_session)
    scope = GapScope(TEST_ORG_ID, program_ids=(s["program_id"],), can_waive=True)
    seen = {g.section_offering_id for g in await service.list_co_gaps(scope)}
    assert s["offerings"]["A"] in seen
    assert other["offerings"]["A"] not in seen
    assert {g.program_id for g in await service.list_po_gaps(scope)} == {s["program_id"]}

    user = User(id=uuid.uuid4(), organization_id=TEST_ORG_ID)

    def manifest(perms: list[str], programs: list[uuid.UUID]) -> PermissionManifestResponse:
        return PermissionManifestResponse(
            user_id=user.id, permissions=perms, program_ids=programs, role_names=[],
            is_super_admin=False,
        )

    coordinator = scope_for(user, manifest(["cqi.read", "cqi.gap.waive"], [s["program_id"]]))
    assert coordinator.program_ids == (s["program_id"],) and coordinator.can_waive
    assert scope_for(user, manifest(["cqi.read", "cqi.gap.waive"], [])).program_ids is None
    teacher = scope_for(user, manifest(["cqi.read"], [s["program_id"]]))
    assert teacher.teacher_user_id == user.id and not teacher.sees_program_gaps


# ── waivers ──────────────────────────────────────────────────────────────────

async def test_waive_and_reopen_are_recorded(
    client: AsyncClient, db_session: AsyncSession, auth_headers, teacher_auth_headers,
):
    s = await _program(db_session)
    await _publish(db_session, s)
    (gap,) = await _co_gaps(db_session, s["offerings"]["A"])

    reason = "Section had a two-week closure; CO2 is re-taught next term."
    resp = await client.post(
        f"/api/v1/cqi/gaps/co/{gap.id}/waive", headers=auth_headers, json={"reason": reason}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["waiver_reason"], body["waived_by_name"]) == (
        "WAIVED", reason, "Test Admin",
    )
    assert body["co_code"] == "CO2"

    # A recompute does not undo a waiver.
    await _publish(db_session, s)
    (gap,) = await _co_gaps(db_session, s["offerings"]["A"])
    assert gap.status == "WAIVED"

    resp = await client.post(f"/api/v1/cqi/gaps/co/{gap.id}/reopen", headers=teacher_auth_headers)
    assert resp.status_code == 403

    resp = await client.post(f"/api/v1/cqi/gaps/co/{gap.id}/reopen", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["waiver_reason"], body["waived_by_name"]) == ("OPEN", None, None)

    resp = await client.post(f"/api/v1/cqi/gaps/co/{gap.id}/reopen", headers=auth_headers)
    assert resp.status_code == 409

    actions = (await db_session.execute(
        select(AuditLog.action, AuditLog.before_status, AuditLog.after_status)
        .where(AuditLog.entity_id == gap.id)
        .order_by(AuditLog.created_at)
    )).all()
    assert [tuple(a) for a in actions] == [
        ("CQI_GAP_WAIVED", "OPEN", "WAIVED"), ("CQI_GAP_REOPENED", "WAIVED", "OPEN"),
    ]


async def test_po_gap_waive_and_reopen(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _program(db_session)
    await _publish(db_session, s)
    po_gap_id = await db_session.scalar(
        select(POAttainmentGap.id).where(POAttainmentGap.program_id == s["program_id"])
    )
    resp = await client.post(
        f"/api/v1/cqi/gaps/po/{po_gap_id}/waive", headers=auth_headers,
        json={"reason": "PO2 is assessed again in the capstone next term."},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "WAIVED"
    resp = await client.post(f"/api/v1/cqi/gaps/po/{po_gap_id}/reopen", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "OPEN"


# ── improvement plans ────────────────────────────────────────────────────────

async def test_accepted_intervention_marks_the_gap_addressed(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _with_course(db_session, await _program(db_session))
    await _publish(db_session, s)
    plan = _plan(s)
    db_session.add(plan)
    await db_session.commit()
    url = f"/api/v1/improvement/plans/{plan.id}/interventions/d1-i1"

    resp = await client.post(url, headers=auth_headers, json={"decision": "ACCEPTED"})
    assert resp.status_code == 200, resp.text
    (gap,) = await _co_gaps(db_session, s["offerings"]["A"])
    assert gap.status == "ADDRESSED"

    (listed,) = (await client.get(
        f"/api/v1/cqi/section-offerings/{s['offerings']['A']}/gaps", headers=auth_headers
    )).json()
    assert listed["plan"]["plan_id"] == str(plan.id)
    assert (listed["plan"]["co_interventions"], listed["plan"]["co_accepted"]) == (1, 1)

    # Still unattained after a recompute: stays addressed.
    await _publish(db_session, s)
    (gap,) = await _co_gaps(db_session, s["offerings"]["A"])
    assert gap.status == "ADDRESSED"

    resp = await client.post(url, headers=auth_headers, json={"decision": "REJECTED"})
    assert resp.status_code == 200, resp.text
    (gap,) = await _co_gaps(db_session, s["offerings"]["A"])
    assert gap.status == "OPEN"


async def test_plan_accepted_before_publishing_addresses_the_new_gap(
    db_session: AsyncSession,
):
    s = await _with_course(db_session, await _program(db_session))
    db_session.add(_plan(s, decisions={"d1-i1": {"decision": "ACCEPTED"}}))
    await db_session.commit()

    await _publish(db_session, s)
    (gap,) = await _co_gaps(db_session, s["offerings"]["A"])
    assert gap.status == "ADDRESSED"
