"""A student sees the same pages signed in and through the public lookup by student ID:
their courses, their curriculum and their skills."""
import uuid

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import Student, StudentEnrollment
from app.modules.curriculum.models import Course, CurriculumCourseSlot, SectionOffering
from tests.conftest import TEST_ORG_ID
from tests.integration.test_fydp_flow import _student_login
from tests.integration.test_integrity_audit import _scenario

API = "/api/v1"


async def _enrolled_student(db: AsyncSession) -> tuple[Student, dict]:
    s = await _scenario(db, [])
    offering = await db.get(SectionOffering, s["offering_id"])
    course = await db.get(Course, s["course_id"])
    student = Student(organization_id=TEST_ORG_ID,
                      student_id_number=f"7{uuid.uuid4().int % 10**11}",
                      full_name="Portal Student", program_id=s["program_id"],
                      batch_id=s["batch_id"])
    db.add(student)
    await db.flush()
    db.add(StudentEnrollment(organization_id=TEST_ORG_ID, student_id=student.id,
                             section_offering_id=offering.id))
    db.add(CurriculumCourseSlot(curriculum_id=offering.curriculum_id, course_id=course.id,
                                is_elective=True))
    await db.commit()
    return student, {"course_code": course.code, **s}


async def test_public_lookup_shows_courses_curriculum_and_skills(
    client: AsyncClient, db_session: AsyncSession
):
    student, s = await _enrolled_student(db_session)
    uid = {"uid": student.student_id_number}

    results = await client.get(f"{API}/public/student-results", params=uid)
    assert results.status_code == 200
    assert results.json()["program_name"].startswith("IA Program")
    assert results.json()["batch_name"].startswith("Batch")

    courses = await client.get(f"{API}/public/student-courses", params=uid)
    assert courses.status_code == 200, courses.text
    [course] = courses.json()
    assert course["course_code"] == s["course_code"]
    assert course["term_name"].startswith("Term")

    curriculum = await client.get(f"{API}/public/student-curriculum", params=uid)
    assert curriculum.status_code == 200, curriculum.text
    body = curriculum.json()
    assert body["effective_year"] == 2026
    assert [(c["code"], c["term"], c["is_elective"]) for c in body["courses"]] == [
        (s["course_code"], None, True)
    ]

    skills = await client.get(f"{API}/public/student-skills", params=uid)
    assert skills.status_code == 200
    assert skills.json()["skills"] == []        # no market analysis yet

    for path in ("student-courses", "student-curriculum", "student-skills"):
        missing = await client.get(f"{API}/public/{path}", params={"uid": "000-nobody"})
        assert missing.status_code == 404


async def test_signed_in_student_sees_the_same_courses_and_curriculum(
    client: AsyncClient, db_session: AsyncSession, auth_headers
):
    student, s = await _enrolled_student(db_session)
    login = await _student_login(client, db_session, auth_headers, student.id,
                                 f"portal-{uuid.uuid4().hex[:8]}@student.example.edu")
    uid = {"uid": student.student_id_number}

    mine = await client.get(f"{API}/students/me/courses", headers=login)
    public = await client.get(f"{API}/public/student-courses", params=uid)
    assert mine.status_code == 200, mine.text
    assert mine.json() == public.json()

    mine = await client.get(f"{API}/students/me/curriculum", headers=login)
    public = await client.get(f"{API}/public/student-curriculum", params=uid)
    assert mine.status_code == 200, mine.text
    assert mine.json() == public.json()


async def test_staff_without_a_linked_student_get_empty_pages(
    client: AsyncClient, auth_headers
):
    assert (await client.get(f"{API}/students/me/courses", headers=auth_headers)).json() == []
    assert (await client.get(f"{API}/students/me/curriculum", headers=auth_headers)).json() is None
