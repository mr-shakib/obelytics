"""FYDP marks entered per student per CO reach each student's own results.

An FYDP (thesis/defense) course is marked like a lab final: one marksheet column per
CO, no exam questions. Once the section's results are published, every student sees
their own CO and PO attainment for the course next to their other courses.
"""

import uuid
from datetime import date

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import ResultPublication, Student, StudentEnrollment
from app.modules.assessment.service import MarksheetService
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    Curriculum,
    Section,
    SectionOffering,
)
from app.modules.obe.models import (
    COPOMappingEntry,
    COPOMappingSet,
    CourseOutcome,
    ProgramOutcome,
)
from app.modules.org.models import Department, Program
from app.modules.ref_data.models import CourseCategory
from tests.conftest import TEST_ORG_ID


async def _fydp_section(db: AsyncSession) -> dict:
    """An FYDP course whose CO1–CO4 map to PO1–PO4, one section, two students."""
    sfx = uuid.uuid4().hex[:8]
    dept = Department(organization_id=TEST_ORG_ID, name=f"CO Dept {sfx}", short_name=f"C{sfx}")
    db.add(dept)
    await db.flush()
    program = Program(
        organization_id=TEST_ORG_ID, department_id=dept.id, title=f"CO Program {sfx}",
        acronym=f"CP{sfx}", program_type="UNDERGRADUATE", minimum_duration_semesters=12,
        total_credits=148, study_mode="FULL_TIME",
    )
    db.add(program)
    await db.flush()
    curriculum = Curriculum(
        organization_id=TEST_ORG_ID, program_id=program.id, name=f"CO Curriculum {sfx}",
        code=f"CC{sfx}", effective_year=2025,
    )
    category = CourseCategory(organization_id=TEST_ORG_ID, name=f"CO Project {sfx}")
    db.add_all([curriculum, category])
    await db.flush()
    course = Course(
        organization_id=TEST_ORG_ID, course_category_id=category.id,
        course_type="THESIS_DEFENSE", code=f"FYDP{sfx}", title="Final Year Design Project",
        credits=6,
    )
    batch = Batch(organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, name=f"B{sfx}")
    term = AcademicTerm(
        organization_id=TEST_ORG_ID, name=f"Term {sfx}", year=7000 + int(sfx[:4], 16) % 2000,
        season="FALL", start_date=date(2026, 9, 1), end_date=date(2026, 12, 20),
        status="ACTIVE",
    )
    section = Section(organization_id=TEST_ORG_ID, name=f"S{sfx}")
    db.add_all([course, batch, term, section])
    await db.flush()
    offering = SectionOffering(
        organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, batch_id=batch.id,
        course_id=course.id, academic_term_id=term.id, section_id=section.id,
    )
    mapping_set = COPOMappingSet(
        organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, course_id=course.id,
    )
    db.add_all([offering, mapping_set])
    await db.flush()
    cos: dict[str, uuid.UUID] = {}
    for n in range(1, 5):
        po = ProgramOutcome(
            organization_id=TEST_ORG_ID, program_id=program.id, code=f"PO{n}",
            statement=f"Program outcome {n}", order_index=n,
        )
        co = CourseOutcome(
            organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, course_id=course.id,
            code=f"CO{n}", statement=f"FYDP course outcome {n}",
        )
        db.add_all([po, co])
        await db.flush()
        db.add(COPOMappingEntry(
            mapping_set_id=mapping_set.id, course_outcome_id=co.id, program_outcome_id=po.id,
            weight=3,
        ))
        cos[co.code] = co.id
    students = [
        Student(
            organization_id=TEST_ORG_ID, student_id_number=f"C{sfx}{i}",
            full_name=f"FYDP Student {i}", program_id=program.id, batch_id=batch.id,
        )
        for i in range(2)
    ]
    db.add_all(students)
    await db.flush()
    enrollments = []
    for st in students:
        enrollment = StudentEnrollment(
            organization_id=TEST_ORG_ID, student_id=st.id, section_offering_id=offering.id,
        )
        db.add(enrollment)
        enrollments.append(enrollment)
    await db.commit()
    return {
        "offering_id": offering.id, "cos": cos,
        "students": [st.id for st in students], "enrollments": [e.id for e in enrollments],
    }


async def test_fydp_marks_per_co_reach_each_students_results(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    s = await _fydp_section(db_session)
    oid = s["offering_id"]

    # This term's FYDP section marks CO1–CO3 only (CO4 is marked in a later phase).
    resp = await client.put(
        f"/api/v1/marksheets/{oid}/questions", headers=auth_headers,
        params={"exam_type": "FINAL"},
        json={"questions": [
            {"label": code, "max_marks": str(max_marks), "course_outcome_id": str(s["cos"][code]),
             "order_index": i}
            for i, (code, max_marks) in enumerate((("CO1", 6), ("CO2", 4), ("CO3", 10)), 1)
        ]},
    )
    assert resp.status_code == 200, resp.text
    columns = {q["label"]: q["id"] for q in resp.json()}

    # One mark per CO per student, each student's own.
    marks = {
        0: {"CO1": "4.5", "CO2": "3", "CO3": "7.5"},   # 75% on every CO
        1: {"CO1": "3", "CO2": "2", "CO3": "5"},       # 50% on every CO
    }
    for i, per_co in marks.items():
        for code, value in per_co.items():
            resp = await client.patch(
                f"/api/v1/marksheets/{oid}/marks", headers=auth_headers,
                json={"question_id": columns[code], "student_enrollment_id":
                      str(s["enrollments"][i]), "marks_obtained": value},
            )
            assert resp.status_code == 200, resp.text

    db_session.add(ResultPublication(
        organization_id=TEST_ORG_ID, section_offering_id=oid, status="PUBLISHED",
    ))
    await db_session.commit()

    marksheets = MarksheetService(db_session)
    for i, pct in ((0, 75.0), (1, 50.0)):
        (course,) = await marksheets.get_results_for_student(s["students"][i], TEST_ORG_ID)
        assert {r["co_code"]: r["attainment_percentage"] for r in course["co_results"]} == {
            "CO1": pct, "CO2": pct, "CO3": pct,
        }
        # PO4's only CO was not marked this term: no data, rather than 0%.
        assert {r["po_code"]: r["attainment_percentage"] for r in course["po_results"]} == {
            "PO1": pct, "PO2": pct, "PO3": pct,
        }
