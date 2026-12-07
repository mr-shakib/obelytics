"""
Uploading FYDP marks from a spreadsheet.

The department keeps the FYDP itself on another platform; Obelytics only needs each
student's final marks per CO. The coordinator (for the whole course) or a section
teacher (for their own section) uploads one file for a course and semester. The file is
checked first (`preview`), and nothing is saved until the same file is sent to `apply`.

The rules are the ones that apply to typing marks into the marksheet: a section teacher
changes only sections they teach, a section whose results were submitted is locked, and
marks change only while the semester is active. Rows for sections that can't be changed
are shown and skipped. Saved marks are ordinary marksheet marks (FINAL, one column per
CO), so submission, approval, publishing and attainment work exactly as for typed marks.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.exceptions import (
    FydpImportNoSectionsError,
    FydpImportNotFydpCourseError,
    FydpImportRejectedError,
)
from app.modules.assessment.fydp_import import (
    Cell,
    FileRow,
    TemplateStudent,
    build_template,
    co_code,
    normalize_student_id,
    parse_marks_file,
)
from app.modules.assessment.models import (
    MarksheetMark,
    MarksheetQuestion,
    ResultPublication,
    Student,
    StudentEnrollment,
)
from app.modules.assessment.schemas import (
    FydpCourse,
    FydpCourseCoMark,
    FydpImportColumn,
    FydpImportPreview,
    FydpImportResult,
    FydpImportRow,
    FydpImportSection,
    FydpImportTerm,
)
from app.modules.audit.writer import write_audit_log
from app.modules.curriculum.exceptions import (
    AcademicTermNotFoundError,
    CourseNotFoundError,
    SectionOfferingNotFoundError,
)
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    FacultyAssignment,
    ModuleLeaderAssignment,
    Section,
    SectionOffering,
)
from app.modules.fydp.models import FYDPCompiledQuestion
from app.modules.obe.models import CourseOutcome

FYDP_COURSE_TYPE = "THESIS_DEFENSE"
EXAM_TYPE = "FINAL"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
# Problems listed one by one before the rest are counted.
MAX_LISTED = 40

# Who may set up the FYDP columns (marks per CO) when the course has none yet:
# everyone who can configure assessments org-wide, a module leader for their own
# course, or nobody (section teachers).
ConfigureScope = Literal["all", "module_leader", "none"]


@dataclass
class _Section:
    offering: SectionOffering
    name: str
    # The course's outcomes in this section's curriculum, by CO code.
    outcomes: dict[str, CourseOutcome]
    # FYDP columns already set up, by CO code.
    questions: dict[str, MarksheetQuestion]
    # Enrolled students, by normalized student ID.
    students: dict[str, tuple[StudentEnrollment, Student]]
    marks: dict[tuple[UUID, UUID], MarksheetMark]  # (question_id, enrollment_id)
    can_configure: bool
    teaches: bool  # always True for uploaders who aren't limited to their own sections
    # Marks compiled from the FYDP boards (the FYDP module): read-only outside the FYDP page.
    from_boards: bool = False
    blocked: str | None = None  # why this upload can't change the section


@dataclass
class _Scope:
    course: Course
    term: AcademicTerm
    sections: list[_Section]
    # Each CO's full marks as set on the course (FYDP course setup), in CO order.
    course_marks: dict[str, Decimal] = field(default_factory=dict)


@dataclass
class _Write:
    section: _Section
    code: str
    enrollment_id: UUID
    absent: bool
    value: Decimal | None
    # Remove a saved "absent" (the student now has marks and this CO has none in the file).
    clear: bool = False


@dataclass
class _Plan:
    scope: _Scope
    preview: FydpImportPreview
    writes: list[_Write] = field(default_factory=list)
    # Sections that get their FYDP columns with this upload, and the columns' full marks
    # (from the course's CO marks, or else from the file's headers).
    set_up: list[_Section] = field(default_factory=list)
    set_up_marks: dict[str, Decimal] = field(default_factory=dict)


def _code(outcome: CourseOutcome) -> str:
    return co_code(outcome.code) or outcome.code.strip().upper()


def _co_number(code: str) -> tuple[int, str]:
    digits = "".join(ch for ch in code if ch.isdigit())
    return (int(digits) if digits else 10**6, code)


def course_co_marks(course: Course) -> dict[str, Decimal]:
    """The full marks of each CO set on an FYDP course, by CO code, in CO order."""
    marks: dict[str, Decimal] = {}
    for item in course.fydp_co_marks or []:
        code = co_code(str(item.get("code", ""))) or str(item.get("code", "")).strip().upper()
        try:
            value = Decimal(str(item.get("max_marks")))
        except (ArithmeticError, ValueError):
            continue
        if code and value > 0:
            marks[code] = value
    return dict(sorted(marks.items(), key=lambda kv: _co_number(kv[0])))


def _marks_text(value: Decimal) -> str:
    return format(Decimal(value).normalize(), "f")


def _cell_text(cell: Cell) -> str:
    if cell.kind == "mark":
        return _marks_text(cell.value)
    if cell.kind == "absent":
        return "A"
    return cell.raw


def _place(row: FileRow, sheet_count: int) -> str:
    return f"Row {row.row}" if sheet_count <= 1 else f'Sheet "{row.sheet}", row {row.row}'


def _where(row: FileRow, sheet_count: int) -> str:
    return f"{_place(row, sheet_count)} ({row.raw_id})"


def _capped(problems: list[str]) -> list[str]:
    if len(problems) <= MAX_LISTED:
        return problems
    rest = len(problems) - MAX_LISTED
    return problems[:MAX_LISTED] + [f"…and {rest} more problem{'s' if rest != 1 else ''}."]


def _ids_text(ids: list[str], limit: int = 12) -> str:
    shown = ", ".join(ids[:limit])
    return shown if len(ids) <= limit else f"{shown} and {len(ids) - limit} more"


def _term_block(term_status: str) -> str | None:
    if term_status == "ACTIVE":
        return None
    if term_status == "UPCOMING":
        return "The semester has not started yet, so marks can't be entered"
    return "The semester is completed, so marks can no longer be changed"


class FydpMarksImportService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── loading ──────────────────────────────────────────────────────────────

    async def _course(self, course_id: UUID, org_id: UUID) -> Course:
        course = await self._session.scalar(
            select(Course).where(Course.id == course_id, Course.organization_id == org_id)
        )
        if course is None:
            raise CourseNotFoundError()
        if course.course_type != FYDP_COURSE_TYPE:
            raise FydpImportNotFydpCourseError()
        return course

    async def _load(
        self,
        org_id: UUID,
        user_id: UUID,
        acting_user_id: UUID | None,
        configure_scope: ConfigureScope,
        course_id: UUID | None,
        term_id: UUID | None,
        section_offering_id: UUID | None,
    ) -> _Scope:
        """
        The course's sections in the semester, with what is set up and saved in each.
        `acting_user_id` is set for section teachers: only their sections can change.
        With `section_offering_id`, only that section can change.
        """
        if section_offering_id is not None:
            target = await self._session.scalar(
                select(SectionOffering).where(
                    SectionOffering.id == section_offering_id,
                    SectionOffering.organization_id == org_id,
                )
            )
            if target is None:
                raise SectionOfferingNotFoundError()
            course_id, term_id = target.course_id, target.academic_term_id
        elif course_id is None or term_id is None:
            raise HTTPException(
                status_code=422,
                detail="Choose a course and a semester, or a section",
            )

        course = await self._course(course_id, org_id)
        term = await self._session.scalar(
            select(AcademicTerm).where(AcademicTerm.id == term_id, AcademicTerm.organization_id == org_id)
        )
        if term is None:
            raise AcademicTermNotFoundError()

        offering_rows = (await self._session.execute(
            select(SectionOffering, Section.name, Batch.name)
            .join(Section, Section.id == SectionOffering.section_id)
            .join(Batch, Batch.id == SectionOffering.batch_id)
            .where(
                SectionOffering.organization_id == org_id,
                SectionOffering.course_id == course.id,
                SectionOffering.academic_term_id == term.id,
            )
        )).all()
        if not offering_rows:
            raise FydpImportNoSectionsError()
        offering_ids = [o.id for o, _, _ in offering_rows]
        several_batches = len({o.batch_id for o, _, _ in offering_rows}) > 1

        outcomes = (await self._session.scalars(
            select(CourseOutcome).where(
                CourseOutcome.organization_id == org_id, CourseOutcome.course_id == course.id
            )
        )).all()
        outcomes_by_curriculum: dict[UUID, dict[str, CourseOutcome]] = defaultdict(dict)
        any_outcome: dict[str, CourseOutcome] = {}
        for outcome in outcomes:
            outcomes_by_curriculum[outcome.curriculum_id].setdefault(_code(outcome), outcome)
            any_outcome.setdefault(_code(outcome), outcome)

        question_rows = (await self._session.execute(
            select(MarksheetQuestion, CourseOutcome.code)
            .join(CourseOutcome, CourseOutcome.id == MarksheetQuestion.course_outcome_id)
            .where(
                MarksheetQuestion.section_offering_id.in_(offering_ids),
                MarksheetQuestion.exam_type == EXAM_TYPE,
            )
            .order_by(MarksheetQuestion.order_index)
        )).all()
        questions: dict[UUID, dict[str, MarksheetQuestion]] = defaultdict(dict)
        for question, code in question_rows:
            questions[question.section_offering_id].setdefault(co_code(code) or code.upper(), question)

        enrollment_rows = (await self._session.execute(
            select(StudentEnrollment, Student)
            .join(Student, Student.id == StudentEnrollment.student_id)
            .where(
                StudentEnrollment.section_offering_id.in_(offering_ids),
                StudentEnrollment.status == "ACTIVE",
            )
            .order_by(Student.student_id_number)
        )).all()
        students: dict[UUID, dict[str, tuple[StudentEnrollment, Student]]] = defaultdict(dict)
        for enrollment, student in enrollment_rows:
            students[enrollment.section_offering_id][normalize_student_id(student.student_id_number)] = (
                enrollment, student
            )

        question_ids = [q.id for by_code in questions.values() for q in by_code.values()]
        marks: dict[tuple[UUID, UUID], MarksheetMark] = {}
        if question_ids:
            for mark in (await self._session.scalars(
                select(MarksheetMark).where(MarksheetMark.question_id.in_(question_ids))
            )).all():
                marks[(mark.question_id, mark.student_enrollment_id)] = mark

        locked = set((await self._session.scalars(
            select(ResultPublication.section_offering_id).where(
                ResultPublication.section_offering_id.in_(offering_ids),
                ResultPublication.organization_id == org_id,
                ResultPublication.status != "DRAFT",
            )
        )).all())
        from_boards = set((await self._session.scalars(
            select(FYDPCompiledQuestion.section_offering_id)
            .where(FYDPCompiledQuestion.section_offering_id.in_(offering_ids))
            .distinct()
        )).all())

        taught: set[UUID] | None = None
        if acting_user_id is not None:
            taught = set((await self._session.scalars(
                select(FacultyAssignment.section_offering_id).where(
                    FacultyAssignment.section_offering_id.in_(offering_ids),
                    FacultyAssignment.user_id == acting_user_id,
                    FacultyAssignment.role_in_course == "SECTION_TEACHER",
                    FacultyAssignment.removed_at.is_(None),
                )
            )).all())

        led_batches: set[UUID] = set()
        if configure_scope == "module_leader":
            led_batches = set((await self._session.scalars(
                select(ModuleLeaderAssignment.batch_id).where(
                    ModuleLeaderAssignment.course_id == course.id,
                    ModuleLeaderAssignment.academic_term_id == term.id,
                    ModuleLeaderAssignment.user_id == user_id,
                    ModuleLeaderAssignment.removed_at.is_(None),
                )
            )).all())

        target_name = None
        sections: list[_Section] = []
        for offering, section_name, batch_name in offering_rows:
            name = f"{section_name} ({batch_name})" if several_batches else section_name
            if offering.id == section_offering_id:
                target_name = name
            section = _Section(
                offering=offering,
                name=name,
                outcomes=outcomes_by_curriculum.get(offering.curriculum_id) or any_outcome,
                questions=questions.get(offering.id, {}),
                students=students.get(offering.id, {}),
                marks=marks,
                can_configure=configure_scope == "all"
                or (configure_scope == "module_leader" and offering.batch_id in led_batches),
                teaches=taught is None or offering.id in taught,
                from_boards=offering.id in from_boards,
            )
            if not section.teaches:
                section.blocked = "You don't teach this section"
            elif offering.id in locked:
                section.blocked = "Results for this section are submitted, so its marks are locked"
            elif section.from_boards:
                # Overwriting them would make the result differ from the boards' decisions.
                section.blocked = (
                    "This section's marks are compiled from the FYDP boards; change them on "
                    "the FYDP page"
                )
            else:
                section.blocked = _term_block(term.status)
            sections.append(section)

        if section_offering_id is not None:
            for section in sections:
                if section.offering.id != section_offering_id:
                    section.blocked = f"This upload is for section {target_name} only"

        sections.sort(key=lambda s: s.name)
        return _Scope(
            course=course, term=term, sections=sections, course_marks=course_co_marks(course)
        )

    # ── courses ──────────────────────────────────────────────────────────────

    async def courses(self, org_id: UUID, acting_user_id: UUID | None) -> list[FydpCourse]:
        """
        Active FYDP courses with each CO's full marks. A section teacher sees only the
        courses they teach a section of; everyone else sees every FYDP course.
        """
        terms_query = (
            select(SectionOffering.course_id, func.count(func.distinct(SectionOffering.academic_term_id)))
            .where(SectionOffering.organization_id == org_id)
            .group_by(SectionOffering.course_id)
        )
        if acting_user_id is not None:
            terms_query = terms_query.join(
                FacultyAssignment, FacultyAssignment.section_offering_id == SectionOffering.id
            ).where(
                FacultyAssignment.user_id == acting_user_id,
                FacultyAssignment.role_in_course == "SECTION_TEACHER",
                FacultyAssignment.removed_at.is_(None),
            )
        terms = dict((await self._session.execute(terms_query)).all())
        courses = (await self._session.scalars(
            select(Course)
            .where(
                Course.organization_id == org_id,
                Course.course_type == FYDP_COURSE_TYPE,
                Course.status == "ACTIVE",
            )
            .order_by(Course.code, Course.title)
        )).all()
        return [
            FydpCourse(
                id=course.id,
                code=course.code,
                title=course.title,
                co_marks=[
                    FydpCourseCoMark(code=code, max_marks=value)
                    for code, value in course_co_marks(course).items()
                ],
                terms=terms.get(course.id, 0),
            )
            for course in courses
            if acting_user_id is None or terms.get(course.id)
        ]

    # ── semesters ────────────────────────────────────────────────────────────

    async def terms(
        self, course_id: UUID, org_id: UUID, acting_user_id: UUID | None
    ) -> list[FydpImportTerm]:
        """Semesters in which the course has sections (a teacher's own sections only)."""
        course = await self._course(course_id, org_id)
        query = (
            select(AcademicTerm, SectionOffering.id)
            .join(SectionOffering, SectionOffering.academic_term_id == AcademicTerm.id)
            .where(SectionOffering.course_id == course.id, SectionOffering.organization_id == org_id)
            .order_by(AcademicTerm.start_date.desc())
        )
        if acting_user_id is not None:
            query = query.join(
                FacultyAssignment, FacultyAssignment.section_offering_id == SectionOffering.id
            ).where(
                FacultyAssignment.user_id == acting_user_id,
                FacultyAssignment.role_in_course == "SECTION_TEACHER",
                FacultyAssignment.removed_at.is_(None),
            )
        terms: dict[UUID, FydpImportTerm] = {}
        for term, _ in (await self._session.execute(query)).all():
            if term.id not in terms:
                terms[term.id] = FydpImportTerm(id=term.id, name=term.name, status=term.status, sections=0)
            terms[term.id].sections += 1
        return list(terms.values())

    # ── template ─────────────────────────────────────────────────────────────

    async def template(
        self,
        org_id: UUID,
        user_id: UUID,
        acting_user_id: UUID | None,
        *,
        course_id: UUID | None,
        term_id: UUID | None,
        section_offering_id: UUID | None,
    ) -> tuple[str, bytes]:
        """A workbook listing the students the uploader may mark, with saved marks filled in."""
        scope = await self._load(
            org_id, user_id, acting_user_id, "none", course_id, term_id, section_offering_id
        )
        # Sections marked through the FYDP boards take no upload, so they get no rows.
        sections = [
            s for s in scope.sections
            if s.teaches and not s.from_boards
            and (section_offering_id is None or s.offering.id == section_offering_id)
        ]

        # Sections already set up show their columns; the others get the course's CO marks.
        full_marks: dict[str, set[Decimal]] = defaultdict(set)
        for section in sections:
            if section.questions:
                for code, question in section.questions.items():
                    full_marks[code].add(Decimal(str(question.max_marks)))
            else:
                for code, value in scope.course_marks.items():
                    full_marks[code].add(value)
        if full_marks:
            columns = [
                (code, next(iter(values)) if len(values) == 1 else None)
                for code, values in sorted(full_marks.items(), key=lambda kv: _co_number(kv[0]))
            ]
        elif scope.course_marks:
            columns = list(scope.course_marks.items())
        else:
            codes = {code for section in sections for code in section.outcomes}
            columns = [(code, None) for code in sorted(codes, key=_co_number)]

        students: list[TemplateStudent] = []
        for section in sections:
            for enrollment, student in section.students.values():
                saved: dict[str, Decimal | str] = {}
                for code, question in section.questions.items():
                    mark = section.marks.get((question.id, enrollment.id))
                    if mark is None:
                        continue
                    if mark.is_absent:
                        saved[code] = "A"
                    elif mark.marks_obtained is not None:
                        saved[code] = Decimal(str(mark.marks_obtained))
                students.append(TemplateStudent(
                    student_id=student.student_id_number,
                    name=student.full_name,
                    section=section.name,
                    marks=saved,
                ))

        label = f"{scope.course.code} {scope.course.title}, {scope.term.name}"
        if section_offering_id is not None and len(sections) == 1:
            label += f", section {sections[0].name}"
        filename = f"{scope.course.code}_{scope.term.name}_FYDP_marks.xlsx".replace(" ", "_")
        return filename, build_template(label, columns, students)

    # ── preview and apply ────────────────────────────────────────────────────

    async def _plan(
        self,
        data: bytes,
        filename: str,
        org_id: UUID,
        user_id: UUID,
        acting_user_id: UUID | None,
        configure_scope: ConfigureScope,
        course_id: UUID | None,
        term_id: UUID | None,
        section_offering_id: UUID | None,
    ) -> _Plan:
        scope = await self._load(
            org_id, user_id, acting_user_id, configure_scope, course_id, term_id, section_offering_id
        )
        parsed = parse_marks_file(data, filename)
        errors: list[str] = list(parsed.errors)
        warnings: list[str] = []
        course_label = scope.course.code

        course_codes = {code for s in scope.sections for code in s.outcomes}
        file_codes = [code for code in sorted(parsed.columns, key=_co_number)]
        unknown_codes = [code for code in file_codes if code not in course_codes]
        if unknown_codes:
            errors.append(
                f"{', '.join(unknown_codes)} {'is' if len(unknown_codes) == 1 else 'are'} not "
                f"{'a course outcome' if len(unknown_codes) == 1 else 'course outcomes'} of "
                f"{course_label}. Check that the file is for this course."
            )
        usable_codes = [code for code in file_codes if code in course_codes]

        # Is there something set up to save into, or will this upload set it up?
        open_sections = [s for s in scope.sections if s.blocked is None]
        set_up = [s for s in open_sections if s.questions]
        course_marks = scope.course_marks
        new_sections: list[_Section] = []
        set_up_marks: dict[str, Decimal] = {}
        if course_marks:
            # The course says how many marks each CO carries (set when it was created), so
            # sections without FYDP columns get them from there, whoever uploads.
            not_set = [code for code in usable_codes if code not in course_marks]
            if not_set:
                one = len(not_set) == 1
                errors.append(
                    f"{', '.join(not_set)} {'has' if one else 'have'} no full marks in "
                    f"{course_label}'s CO marks ({', '.join(course_marks)}). Add "
                    f"{'it' if one else 'them'} to the course's FYDP CO marks, or remove the "
                    f"column{'' if one else 's'}."
                )
                usable_codes = [code for code in usable_codes if code in course_marks]
            new_sections = [s for s in open_sections if not s.questions]
            if new_sections:
                set_up_marks = dict(course_marks)
                for section in new_sections:
                    absent = [code for code in course_marks if code not in section.outcomes]
                    if absent:
                        errors.append(
                            f"Section {section.name}'s curriculum has no {', '.join(absent)} for "
                            f"{course_label}. Add the course outcomes first (Course Outcomes)."
                        )
        elif open_sections and not set_up and parsed.sheets_read and usable_codes:
            # A CO column with no full marks and no marks at all (e.g. an unused column of
            # the template) is left out rather than set up.
            usable_codes = [
                code for code in usable_codes
                if parsed.columns[code].full_marks is not None
                or any(code in r.cells and r.cells[code].kind != "blank" for r in parsed.rows)
            ]
            without_full = [code for code in usable_codes if parsed.columns[code].full_marks is None]
            zero_full = [code for code in usable_codes if parsed.columns[code].full_marks == 0]
            if not all(s.can_configure for s in open_sections):
                errors.append(
                    "FYDP marks are not set up for this course yet. The program coordinator or "
                    "module leader sets how many marks each CO carries (Course → Assessment → "
                    "FYDP Marks Configuration); then upload the file again."
                )
            elif without_full:
                errors.append(
                    "FYDP marks are not set up for this course yet. Write the full marks in each "
                    'CO header, for example "CO1 (10)", and this upload will set them up. '
                    f"Full marks are missing for {', '.join(without_full)}."
                )
            elif zero_full:
                errors.append(f"Full marks must be more than 0 ({', '.join(zero_full)}).")
            else:
                new_sections = list(open_sections)
                set_up_marks = {code: parsed.columns[code].full_marks for code in usable_codes}
                for section in open_sections:
                    absent = [code for code in usable_codes if code not in section.outcomes]
                    if absent:
                        errors.append(
                            f"Section {section.name}'s curriculum has no {', '.join(absent)} for "
                            f"{course_label}."
                        )
        elif set_up:
            for section in open_sections:
                if not section.questions:
                    section.blocked = (
                        "FYDP marks are not set up for this section yet (FYDP Marks Configuration)"
                    )
            open_sections = [s for s in open_sections if s.blocked is None]
        sets_up_columns = bool(new_sections)
        new_ids = {s.offering.id for s in new_sections}

        # Columns: what the file says against what is set up (or will be).
        columns: list[FydpImportColumn] = []
        set_up_codes = {code for s in open_sections for code in s.questions} | set(set_up_marks)
        for code in usable_codes:
            column = parsed.columns[code]
            configured = {Decimal(str(s.questions[code].max_marks)) for s in open_sections if code in s.questions}
            if code in set_up_marks:
                configured.add(set_up_marks[code])
            full = next(iter(configured)) if len(configured) == 1 else None
            if set_up_codes and not configured:
                errors.append(
                    f"{code} is not part of the FYDP marks set up for {course_label} "
                    f"({', '.join(sorted(set_up_codes, key=_co_number)) or 'none'}). Add it in "
                    "FYDP Marks Configuration, or remove the column."
                )
            mismatched = sorted(m for m in configured if column.full_marks is not None and m != column.full_marks)
            if mismatched:
                errors.append(
                    f'The column "{column.header}" gives {_marks_text(column.full_marks)} full marks, '
                    f"but {code} carries {', '.join(_marks_text(m) for m in mismatched)} marks "
                    f"in {course_label}. Fix the header or the FYDP Marks Configuration."
                )
            columns.append(FydpImportColumn(
                code=code, header=column.header, file_full_marks=column.full_marks, full_marks=full
            ))
        missing_codes = sorted(set_up_codes - set(usable_codes), key=_co_number)
        if missing_codes and parsed.sheets_read:
            warnings.append(
                f"The file has no column for {', '.join(missing_codes)}; "
                f"{'that CO keeps its' if len(missing_codes) == 1 else 'those COs keep their'} saved marks."
            )

        # Rows: who each student is, and what changes.
        by_id: dict[str, list[tuple[_Section, StudentEnrollment, Student]]] = defaultdict(list)
        for section in scope.sections:
            for student_id, (enrollment, student) in section.students.items():
                by_id[student_id].append((section, enrollment, student))

        sheet_count = len(parsed.sheets_read)
        seen: dict[str, FileRow] = {}
        rows: list[FydpImportRow] = []
        writes: list[_Write] = []
        unknown_ids: list[str] = []
        in_file: dict[UUID, int] = defaultdict(int)
        to_save: dict[UUID, int] = defaultdict(int)
        skipped: dict[str, int] = defaultdict(int)
        changed_students: set[UUID] = set()

        for row in parsed.rows:
            shown = {code: _cell_text(cell) for code, cell in row.cells.items() if code in course_codes}
            hits = by_id.get(row.student_id, [])
            if not hits:
                unknown_ids.append(row.raw_id)
                rows.append(FydpImportRow(
                    sheet=row.sheet, row=row.row, student_id=row.raw_id, name=row.name, marks=shown,
                    status="unknown", note=f"Not enrolled in {course_label} in {scope.term.name}",
                ))
                continue
            if len(hits) > 1:
                errors.append(
                    f"{row.raw_id} ({_place(row, sheet_count).lower()}) is enrolled in more than one section of {course_label}: "
                    f"{', '.join(h[0].name for h in hits)}. Fix the enrollment first."
                )
                continue
            section, enrollment, student = hits[0]
            entry = FydpImportRow(
                sheet=row.sheet, row=row.row, student_id=student.student_id_number,
                name=student.full_name, section_name=section.name, marks=shown, status="ok",
            )
            rows.append(entry)
            in_file[section.offering.id] += 1
            if row.student_id in seen:
                first = seen[row.student_id]
                errors.append(
                    f"{student.student_id_number} is in the file twice ({_place(first, sheet_count).lower()} "
                    f"and {_place(row, sheet_count).lower()}). Keep one row."
                )
                entry.status, entry.note = "skipped", "Duplicate row"
                continue
            seen[row.student_id] = row
            if section.blocked:
                entry.status, entry.note = "skipped", section.blocked
                skipped[section.blocked] += 1
                continue

            # Absent is for the whole FYDP, as in the marksheet (one Absent box per student):
            # "A" in every CO column, or marks; never both in one row.
            if section.offering.id in new_ids:
                columns_here = {code: (full, None) for code, full in set_up_marks.items()}
            else:
                columns_here = {
                    code: (Decimal(str(q.max_marks)), section.marks.get((q.id, enrollment.id)))
                    for code, q in section.questions.items()
                }
            given = {
                code: row.cells[code] for code in usable_codes
                if code in columns_here and code in row.cells and row.cells[code].kind != "blank"
            }
            invalid = [code for code, cell in given.items() if cell.kind == "invalid"]
            for code in invalid:
                errors.append(
                    f'{_where(row, sheet_count)}: {code} is "{given[code].raw}", which is not a mark. '
                    'Use a number, "A" for absent, or leave the cell empty.'
                )
            absent_codes = [code for code, cell in given.items() if cell.kind == "absent"]
            marked_codes = [code for code, cell in given.items() if cell.kind == "mark"]
            if invalid:
                continue
            if absent_codes and marked_codes:
                errors.append(
                    f"{_where(row, sheet_count)} is absent (A) for {', '.join(absent_codes)} but has marks "
                    f"for {', '.join(marked_codes)}. Absent means absent for the whole FYDP: write A in "
                    "every CO, or give a mark in every CO (0 if nothing was earned)."
                )
                continue

            row_writes: list[_Write] = []
            if absent_codes:
                for code, (_, saved) in columns_here.items():
                    if saved is None or not saved.is_absent:
                        row_writes.append(_Write(section, code, enrollment.id, True, None))
            for code in marked_codes:
                cell = given[code]
                full, saved = columns_here[code]
                if full is not None and cell.value > full:
                    errors.append(
                        f"{_where(row, sheet_count)}: {code} is {_marks_text(cell.value)}, more than "
                        f"its full marks ({_marks_text(full)})."
                    )
                    continue
                if (
                    saved is not None and not saved.is_absent and saved.marks_obtained is not None
                    and Decimal(str(saved.marks_obtained)) == cell.value
                ):
                    continue  # already saved
                row_writes.append(_Write(section, code, enrollment.id, False, cell.value))
            if marked_codes:
                # No longer absent: drop "absent" left on COs the file gives no mark for.
                for code, (_, saved) in columns_here.items():
                    if code not in given and saved is not None and saved.is_absent:
                        row_writes.append(_Write(section, code, enrollment.id, False, None, clear=True))
            if row_writes:
                writes.extend(row_writes)
                to_save[section.offering.id] += len(row_writes)
                changed_students.add(enrollment.id)

        if unknown_ids:
            warnings.append(
                f"{len(unknown_ids)} student{' is' if len(unknown_ids) == 1 else 's are'} in the file but "
                f"not enrolled in {course_label} in {scope.term.name}, so "
                f"{'that row is' if len(unknown_ids) == 1 else 'those rows are'} ignored: "
                f"{_ids_text(unknown_ids)}."
            )
        for reason, count in skipped.items():
            warnings.append(f"{count} student{' is' if count == 1 else 's are'} skipped. {reason}.")

        missing_students: list[str] = []
        for section in open_sections:
            for student_id, (_, student) in section.students.items():
                if student_id not in seen:
                    missing_students.append(f"{student.student_id_number} {student.full_name}")
        if missing_students and parsed.sheets_read:
            warnings.append(
                f"{len(missing_students)} enrolled student{' is' if len(missing_students) == 1 else 's are'} "
                "not in the file; their saved marks stay as they are."
            )

        if not errors and parsed.sheets_read and not writes:
            warnings.append(
                "Nothing to save: the file has no new or changed marks for the sections you can change."
            )

        sections = [
            FydpImportSection(
                section_offering_id=s.offering.id,
                section_name=s.name,
                enrolled=len(s.students),
                in_file=in_file[s.offering.id],
                marks_to_save=to_save[s.offering.id],
                editable=s.blocked is None,
                reason=s.blocked,
            )
            for s in scope.sections
        ]
        preview = FydpImportPreview(
            course_code=scope.course.code,
            course_title=scope.course.title,
            term_name=scope.term.name,
            columns=columns,
            sections=sections,
            rows=rows,
            errors=_capped(errors),
            warnings=warnings,
            missing_students=missing_students,
            sheets_read=parsed.sheets_read,
            ignored_headers=parsed.ignored_headers,
            sets_up_columns=sets_up_columns,
            marks_to_save=len(writes),
            students_to_update=len(changed_students),
            can_import=not errors and bool(writes),
        )
        return _Plan(
            scope=scope, preview=preview, writes=writes,
            set_up=new_sections, set_up_marks=set_up_marks,
        )

    async def preview(self, data: bytes, filename: str, org_id: UUID, user_id: UUID,
                      acting_user_id: UUID | None, configure_scope: ConfigureScope, *,
                      course_id: UUID | None, term_id: UUID | None,
                      section_offering_id: UUID | None) -> FydpImportPreview:
        plan = await self._plan(data, filename, org_id, user_id, acting_user_id, configure_scope,
                                course_id, term_id, section_offering_id)
        return plan.preview

    async def apply(self, data: bytes, filename: str, org_id: UUID, user_id: UUID,
                    acting_user_id: UUID | None, configure_scope: ConfigureScope, *,
                    course_id: UUID | None, term_id: UUID | None,
                    section_offering_id: UUID | None) -> FydpImportResult:
        """Check the file again and save it, all or nothing."""
        plan = await self._plan(data, filename, org_id, user_id, acting_user_id, configure_scope,
                                course_id, term_id, section_offering_id)
        preview = plan.preview
        if preview.errors:
            more = len(preview.errors) - 1
            raise FydpImportRejectedError(
                preview.errors[0] + (f" ({more} more problem{'s' if more != 1 else ''}.)" if more else "")
            )
        if not plan.writes:
            raise FydpImportRejectedError(
                "Nothing to save: the file has no new or changed marks for the sections you can change."
            )

        sections = {s.offering.id: s for s in plan.set_up}
        sections.update({w.section.offering.id: w.section for w in plan.writes})
        if plan.set_up:
            for section in plan.set_up:
                for order, (code, full) in enumerate(plan.set_up_marks.items()):
                    question = MarksheetQuestion(
                        organization_id=org_id,
                        section_offering_id=section.offering.id,
                        exam_type=EXAM_TYPE,
                        label=code,
                        max_marks=full,
                        course_outcome_id=section.outcomes[code].id,
                        order_index=order,
                    )
                    self._session.add(question)
                    section.questions[code] = question
            await self._session.flush()

        counts: dict[UUID, int] = defaultdict(int)
        students: dict[UUID, set[UUID]] = defaultdict(set)
        for write in plan.writes:
            question = write.section.questions[write.code]
            mark = write.section.marks.get((question.id, write.enrollment_id))
            counts[write.section.offering.id] += 1
            students[write.section.offering.id].add(write.enrollment_id)
            if write.clear:
                if mark is not None:
                    await self._session.delete(mark)
                    del write.section.marks[(question.id, write.enrollment_id)]
                continue
            if mark is None:
                mark = MarksheetMark(
                    organization_id=org_id,
                    question_id=question.id,
                    student_enrollment_id=write.enrollment_id,
                )
                self._session.add(mark)
                write.section.marks[(question.id, write.enrollment_id)] = mark
            mark.marks_obtained = write.value
            mark.is_absent = write.absent
            mark.entered_by_user_id = user_id

        for offering_id, section in sections.items():
            write_audit_log(
                self._session,
                entity_type="section_offering",
                entity_id=offering_id,
                action="FYDP_MARKS_IMPORTED",
                org_id=org_id,
                actor_user_id=user_id,
                extra={
                    "file": filename,
                    "course_code": plan.scope.course.code,
                    "term": plan.scope.term.name,
                    "section": section.name,
                    "marks_saved": counts[offering_id],
                    "students": len(students[offering_id]),
                    "set_up_columns": preview.sets_up_columns,
                },
            )
        await self._session.commit()
        return FydpImportResult(
            marks_saved=len(plan.writes),
            students=preview.students_to_update,
            sections=sorted(section.name for section in sections.values()),
            set_up_columns=preview.sets_up_columns,
        )
