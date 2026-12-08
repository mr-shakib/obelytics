"""What a student sees about themselves: their courses and their curriculum.

The same data serves the signed-in student portal and the public lookup by student ID,
so a student sees the same pages either way. Only what is already shown on a published
result or a course outline is returned: no marks, no contact details.
"""

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import ResultPublication, Student, StudentEnrollment
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    CourseCOMarks,
    Curriculum,
    CurriculumCourseSlot,
    CurriculumTermDefinition,
    FacultyAssignment,
    Section,
    SectionOffering,
)
from app.modules.iam.models import User
from app.modules.org.models import Program
from app.modules.ref_data.models import AssessmentType


async def student_identity(db: AsyncSession, student: Student) -> dict:
    """Program and batch names for the header of a student's pages."""
    program = await db.scalar(select(Program.title).where(Program.id == student.program_id))
    batch = await db.scalar(select(Batch.name).where(Batch.id == student.batch_id))
    return {"program_name": program, "batch_name": batch}


async def student_courses(db: AsyncSession, student: Student) -> list[dict]:
    """Every section the student is enrolled in, newest term first: the course, section,
    teacher, term, whether the result is published, and the course's assessment tools
    with their marks."""
    rows = (await db.execute(
        select(SectionOffering, Course, Section.name, AcademicTerm.name, StudentEnrollment.id)
        .join(SectionOffering, SectionOffering.id == StudentEnrollment.section_offering_id)
        .join(Course, Course.id == SectionOffering.course_id)
        .join(Section, Section.id == SectionOffering.section_id)
        .join(AcademicTerm, AcademicTerm.id == SectionOffering.academic_term_id)
        .where(StudentEnrollment.student_id == student.id, StudentEnrollment.status != "WITHDRAWN")
        .order_by(AcademicTerm.start_date.desc(), Course.code)
    )).all()
    if not rows:
        return []
    offering_ids = [offering.id for offering, *_ in rows]

    teachers: dict = defaultdict(list)
    for offering_id, name in (await db.execute(
        select(FacultyAssignment.section_offering_id, User.full_name)
        .join(User, User.id == FacultyAssignment.user_id)
        .where(
            FacultyAssignment.section_offering_id.in_(offering_ids),
            FacultyAssignment.role_in_course == "SECTION_TEACHER",
            FacultyAssignment.removed_at.is_(None),
        )
        .order_by(FacultyAssignment.assigned_at)
    )).all():
        teachers[offering_id].append(name)

    published = set((await db.execute(
        select(ResultPublication.section_offering_id).where(
            ResultPublication.section_offering_id.in_(offering_ids),
            ResultPublication.status == "PUBLISHED",
        )
    )).scalars().all())

    # Assessment tools: the course outline's marks per tool, in the offering's curriculum.
    pairs = {(offering.course_id, offering.curriculum_id) for offering, *_ in rows}
    tools: dict = defaultdict(list)
    for course_id, curriculum_id, name, marks in (await db.execute(
        select(CourseCOMarks.course_id, CourseCOMarks.curriculum_id, AssessmentType.name,
               func.sum(CourseCOMarks.marks))
        .join(AssessmentType, AssessmentType.id == CourseCOMarks.assessment_type_id)
        .where(CourseCOMarks.course_id.in_({c for c, _ in pairs}))
        .group_by(CourseCOMarks.course_id, CourseCOMarks.curriculum_id, AssessmentType.name)
        .order_by(func.sum(CourseCOMarks.marks).desc())
    )).all():
        if (course_id, curriculum_id) in pairs:
            tools[(course_id, curriculum_id)].append((name, float(marks)))

    courses = []
    for offering, course, section_name, term_name, enrollment_id in rows:
        course_tools = tools.get((offering.course_id, offering.curriculum_id), [])
        total = sum(marks for _, marks in course_tools)
        courses.append({
            "id": enrollment_id,
            "course_code": course.code,
            "course_title": course.title,
            "credits": course.credits,
            "section": section_name,
            "faculty_name": ", ".join(teachers.get(offering.id, [])),
            "term_name": term_name,
            "status": "PUBLISHED" if offering.id in published else offering.status,
            "assessments": [
                {"title": name, "type": name, "total_marks": marks,
                 "weightage": round(marks / total * 100, 1) if total else 0}
                for name, marks in course_tools
            ],
        })
    return courses


async def student_curriculum(db: AsyncSession, student: Student) -> dict | None:
    """The curriculum of the student's batch: its courses by semester, electives last."""
    if student.batch_id is None:
        return None
    curriculum = (await db.execute(
        select(Curriculum).join(Batch, Batch.curriculum_id == Curriculum.id)
        .where(Batch.id == student.batch_id)
    )).scalar_one_or_none()
    if curriculum is None:
        return None
    program = await db.scalar(select(Program.title).where(Program.id == curriculum.program_id))
    slots = (await db.execute(
        select(Course, CurriculumTermDefinition.term_number, CurriculumCourseSlot.is_elective)
        .join(Course, Course.id == CurriculumCourseSlot.course_id)
        .outerjoin(
            CurriculumTermDefinition,
            CurriculumTermDefinition.id == CurriculumCourseSlot.curriculum_term_definition_id,
        )
        .where(CurriculumCourseSlot.curriculum_id == curriculum.id)
        .order_by(CurriculumTermDefinition.term_number.nulls_last(), Course.code)
    )).all()
    return {
        "program_name": program or curriculum.name,
        "curriculum_name": curriculum.name,
        "version": str(curriculum.version_number),
        "effective_year": curriculum.effective_year,
        "courses": [
            {"code": course.code, "title": course.title, "credits": course.credits,
             "term": term_number, "type": course.course_type, "is_elective": is_elective}
            for course, term_number, is_elective in slots
        ],
    }
