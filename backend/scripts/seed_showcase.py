"""
Seed a synthetic showcase of the result workflow into a DEMO organization.

Run (backend dir, venv active), after seed_demo_courses, seed_authoring_demo and
seed_fydp_demo:
    python -m scripts.seed_showcase --org-id <demo org id> [--password <pw>]
                                   [--fydp-sample-out PATH]

It adds a cohort that has already finished two semesters, and puts the current
semester's courses at every step of the result workflow, so it can be shown live:

  - Batch 2026: 150 synthetic students (26-CSE-001…) in sections A–E, twelve synthetic
    teachers and a module leader for every course
  - Spring 2026 (CSE101–103) and Summer 2026 (CSE104–106): marks entered, end reports
    submitted, approved by the module leader and the program coordinator, published
  - Fall 2026, the current semester, CSE201 Algorithms (the showcase course):
      A published · B rejected once by the module leader, fixed, resubmitted and
      approved, now with the program coordinator · C and D submitted, waiting for the
      module leader · E still being marked (no final marks yet for some students)
  - Fall 2026 CSE202 and CSE203: mid-term marks entered, nothing submitted
  - Batch 2023 (48 final-year students, 23-CSE-001…, sections A–C): CSE401 published
    in Summer 2026, and the FYDP course CSE499 in Fall 2026, its marks uploaded by
    the FYDP Committee as a spreadsheet: A published · B submitted, waiting for the
    module leader · C has no marks yet (--fydp-sample-out writes a filled file for it,
    to upload live)
  - Two student logins: student.a@ (a section A student of Batch 2026) and
    student.fydp@ (an FYDP section A student)

Results move through the real services (end report submission, module leader and
program coordinator approval, publishing), so audit trail, notifications, attainment
and CQI gaps are what the app itself leaves. Times are then set back to when each
step would have happened. Every person and mark is synthetic.

Only runs on an organization flagged is_demo, and only once: it stops if Batch 2026
already exists.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import os
import random
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import load_workbook
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.security import hash_password
from app.modules.approval.models import ReviewComment
from app.modules.approval.service import ReviewCommentService
from app.modules.assessment.fydp_import_service import FydpMarksImportService
from app.modules.assessment.models import (
    CourseEndReport,
    MarksheetMark,
    MarksheetQuestion,
    ResultPublication,
    Student,
    StudentEnrollment,
)
from app.modules.assessment.schemas import CourseEndReportSubmit, UnattainedCOExplanation
from app.modules.assessment.service import (
    CourseEndReportService,
    MarksheetService,
    ResultPublicationService,
)
from app.modules.audit.models import AuditLog
from app.modules.cqi.models import POAttainmentGap
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    BatchTermCalendar,
    Course,
    CourseCOMarks,
    Curriculum,
    Section,
    SectionOffering,
)
from app.modules.curriculum.schemas import FacultyAssignmentCreate, ModuleLeaderAssignmentCreate
from app.modules.curriculum.service import FacultyAssignmentService, ModuleLeaderAssignmentService
from app.modules.iam.models import PasswordCredential, Role, User, UserRoleAssignment
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.cqi_register import CqiRegisterService
from app.modules.iqac.models import EvidenceDocument
from app.modules.iqac.schemas import CqiItemCreate
from app.modules.notification.models import Notification
from app.modules.obe.models import CourseOutcome, ProgramOutcome
from app.modules.org.models import Organization, Program
from app.modules.ref_data.models import AssessmentType

DOMAIN = "demo.example.edu"
SHOWCASE = "CSE201"
FYDP = "CSE499"

TEACHERS = [
    ("nusrat.jahan", "Dr. Nusrat Jahan", "Associate Professor"),
    ("tanvir.hasan", "Md. Tanvir Hasan", "Assistant Professor"),
    ("farhana.akter", "Farhana Akter", "Lecturer"),
    ("sadia.islam", "Sadia Islam", "Senior Lecturer"),
    ("mahmudul.karim", "Dr. Mahmudul Karim", "Professor"),
    ("arif.hossain", "Arif Hossain", "Lecturer"),
    ("tasnim.rahman", "Tasnim Rahman", "Lecturer"),
    ("kamrul.ahsan", "Kamrul Ahsan", "Assistant Professor"),
    ("shirin.sultana", "Shirin Sultana", "Senior Lecturer"),
    ("imran.chowdhury", "Imran Chowdhury", "Assistant Professor"),
    ("nadia.afrin", "Nadia Afrin", "Lecturer"),
    ("zahid.hasan", "Dr. Zahid Hasan", "Associate Professor"),
]
# Module leader of each course (index into TEACHERS).
MODULE_LEADERS = {
    "CSE101": 1, "CSE102": 4, "CSE103": 7, "CSE104": 9, "CSE105": 3, "CSE106": 11,
    "CSE201": 0, "CSE202": 8, "CSE203": 5, "CSE401": 11, "CSE499": 4,
}

FIRST = [
    "Ayesha", "Tahmid", "Nafisa", "Sabbir", "Maliha", "Rakib", "Sumaiya", "Fahim", "Tanjila",
    "Mehedi", "Raisa", "Shakil", "Anika", "Junayed", "Lamia", "Sajid", "Fariha", "Nayeem",
    "Mim", "Rifat", "Sharmin", "Ashik", "Tasfia", "Riyad", "Nabila", "Siam", "Jannat",
    "Tamim", "Ishrat", "Mahin", "Afsana", "Rashed", "Samia", "Hasib", "Tahsin", "Nowshin",
    "Shihab", "Mithila", "Asif", "Rumana", "Zarif", "Proma", "Labib", "Sanjida", "Ehsan",
]
LAST = [
    "Rahman", "Hossain", "Islam", "Ahmed", "Akter", "Chowdhury", "Khan", "Hasan", "Sarker",
    "Uddin", "Talukder", "Karim", "Siddique", "Begum", "Mahmud", "Haque", "Alam", "Biswas",
    "Roy", "Das", "Saha", "Mondal", "Kabir", "Sultana", "Miah",
]

SPRING = ("Spring 2026", 2026, "SPRING", date(2026, 1, 10), date(2026, 4, 30))
SUMMER = ("Summer 2026", 2026, "SUMMER", date(2026, 5, 1), date(2026, 8, 31))
FALL = ("Fall 2026", 2026, "FALL", date(2026, 9, 1), date(2026, 12, 31))


async def _one(db: AsyncSession, stmt):
    return (await db.execute(stmt)).scalar_one_or_none()


def _half(value: float) -> Decimal:
    return Decimal(str(round(value * 2) / 2))


class Showcase:
    def __init__(self, db: AsyncSession, org: Organization, password: str) -> None:
        self.db = db
        self.org = org
        self.org_id = org.id
        self.password_hash = hash_password(password)
        self.rng = random.Random(4242)
        self.ability: dict[UUID, float] = {}
        self.roles: dict[str, Role] = {}
        # Times each step is set back to, by publication id.
        self.timeline: dict[UUID, dict[str, datetime]] = {}

    # ── people ────────────────────────────────────────────────────────────────

    async def role(self, name: str) -> Role:
        if name not in self.roles:
            role = await _one(self.db, select(Role).where(
                Role.organization_id == self.org_id, Role.name == name))
            if role is None:
                sys.exit(f"Role {name!r} is missing; run seed_superadmin first.")
            self.roles[name] = role
        return self.roles[name]

    async def user(self, email: str, name: str, *, designation: str | None = None,
                   roles: tuple[str, ...] = (), department_id: UUID | None = None,
                   employee_id: str | None = None, student: Student | None = None,
                   program_id: UUID | None = None) -> User:
        user = await _one(self.db, select(User).where(User.email == email))
        if user is None:
            parts = name.replace("Dr. ", "").replace("Md. ", "").split()
            user = User(organization_id=self.org_id, email=email, full_name=name,
                        first_name=parts[0], last_name=parts[-1],
                        employee_id=employee_id or email.split("@")[0].upper()[:40],
                        designation=designation, department_id=department_id,
                        faculty_type="FULL_TIME" if student is None else None,
                        status="ACTIVE", linked_student_id=student.id if student else None)
            self.db.add(user)
            await self.db.flush()
            self.db.add(PasswordCredential(user_id=user.id, hashed_password=self.password_hash,
                                           must_change_password=False))
        elif user.organization_id != self.org_id:
            sys.exit(f"{email} belongs to another organization; stopping.")
        for role_name in roles:
            role = await self.role(role_name)
            scope_type, scope_id = ("PROGRAM", program_id) if role_name == "Student" else ("GLOBAL", None)
            exists = await _one(self.db, select(UserRoleAssignment.id).where(
                UserRoleAssignment.user_id == user.id, UserRoleAssignment.role_id == role.id,
                UserRoleAssignment.removed_at.is_(None)))
            if exists is None:
                self.db.add(UserRoleAssignment(user_id=user.id, role_id=role.id, scope_type=scope_type,
                                               scope_id=scope_id, assigned_by=None))
        return user

    async def students(self, batch: Batch, program_id: UUID, prefix: str, sections: list[str],
                       per_section: int, mean: float) -> dict[str, list[Student]]:
        names: set[str] = set()
        out: dict[str, list[Student]] = {}
        n = 0
        for section in sections:
            out[section] = []
            for _ in range(per_section):
                n += 1
                while True:
                    name = f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}"
                    if name not in names:
                        names.add(name)
                        break
                number = f"{prefix}-{n:03d}"
                student = Student(organization_id=self.org_id, student_id_number=number,
                                  full_name=name, email=f"{prefix.lower()}{n:03d}@student.example.edu",
                                  program_id=program_id, batch_id=batch.id)
                self.db.add(student)
                out[section].append(student)
        await self.db.flush()
        for group in out.values():
            for student in group:
                self.ability[student.id] = min(max(self.rng.gauss(mean, 0.13), 0.22), 0.97)
        return out

    # ── structure ─────────────────────────────────────────────────────────────

    async def term(self, spec, status: str) -> AcademicTerm:
        name, year, season, start, end = spec
        term = await _one(self.db, select(AcademicTerm).where(
            AcademicTerm.organization_id == self.org_id, AcademicTerm.year == year,
            AcademicTerm.season == season))
        if term is None:
            term = AcademicTerm(organization_id=self.org_id, name=name, year=year, season=season,
                                start_date=start, end_date=end, status=status)
            self.db.add(term)
        term.status = status
        await self.db.flush()
        return term

    async def batch(self, curriculum: Curriculum, name: str, intake: int, start: date,
                    calendar: dict[int, AcademicTerm]) -> Batch:
        batch = Batch(organization_id=self.org_id, curriculum_id=curriculum.id, name=name,
                      intake_year=intake, start_date=start, term_system="SEMESTER",
                      num_semesters=8, status="ACTIVE")
        self.db.add(batch)
        await self.db.flush()
        for number, term in calendar.items():
            self.db.add(BatchTermCalendar(batch_id=batch.id, term_number=number, academic_term_id=term.id))
        await self.db.flush()
        return batch

    async def section(self, name: str) -> Section:
        section = await _one(self.db, select(Section).where(
            Section.organization_id == self.org_id, Section.name == name))
        if section is None:
            section = Section(organization_id=self.org_id, name=name, capacity=40)
            self.db.add(section)
            await self.db.flush()
        return section

    async def offer(self, curriculum: Curriculum, batch: Batch, course: Course, term: AcademicTerm,
                    section_name: str, teacher: User, students: list[Student]) -> SectionOffering:
        section = await self.section(section_name)
        offering = SectionOffering(
            organization_id=self.org_id, curriculum_id=curriculum.id, batch_id=batch.id,
            course_id=course.id, academic_term_id=term.id, section_id=section.id,
            status="COMPLETED" if term.status == "COMPLETED" else "ACTIVE")
        self.db.add(offering)
        await self.db.flush()
        for student in students:
            self.db.add(StudentEnrollment(organization_id=self.org_id, student_id=student.id,
                                          section_offering_id=offering.id, status="ACTIVE"))
        await self.db.flush()
        await self.db.commit()
        await FacultyAssignmentService(self.db).assign(
            FacultyAssignmentCreate(section_offering_id=offering.id, user_id=teacher.id,
                                    role_in_course="SECTION_TEACHER"), self.org_id)
        await self.db.commit()
        return offering

    async def module_leader(self, batch: Batch, term: AcademicTerm, course: Course, user: User) -> None:
        await ModuleLeaderAssignmentService(self.db).assign(
            ModuleLeaderAssignmentCreate(batch_id=batch.id, academic_term_id=term.id,
                                         course_id=course.id, user_id=user.id), self.org_id)
        await self.db.commit()

    # ── marks ─────────────────────────────────────────────────────────────────

    async def plan(self, curriculum: Curriculum, course: Course) -> dict[str, list[tuple[UUID, Decimal]]]:
        """(CO, full marks) of the mid-term and final questions, from the course's CO marks."""
        rows = (await self.db.execute(
            select(CourseCOMarks, AssessmentType.name)
            .join(AssessmentType, AssessmentType.id == CourseCOMarks.assessment_type_id)
            .join(CourseOutcome, CourseOutcome.id == CourseCOMarks.course_outcome_id)
            .where(CourseCOMarks.curriculum_id == curriculum.id, CourseCOMarks.course_id == course.id,
                   AssessmentType.name.in_(["Mid-term Exam", "Final Exam"]))
            .order_by(CourseOutcome.code)
        )).all()
        plan: dict[str, list[tuple[UUID, Decimal]]] = {"MID": [], "FINAL": []}
        for mark, type_name in rows:
            if Decimal(str(mark.marks)) > 0:
                plan["MID" if type_name == "Mid-term Exam" else "FINAL"].append(
                    (mark.course_outcome_id, Decimal(str(mark.marks))))
        if not plan["FINAL"]:
            outcomes = (await self.db.execute(select(CourseOutcome.id).where(
                CourseOutcome.curriculum_id == curriculum.id, CourseOutcome.course_id == course.id)
                .order_by(CourseOutcome.code))).scalars().all()
            plan["FINAL"] = [(co, Decimal("10")) for co in outcomes]
        return plan

    async def marks(self, offering: SectionOffering, plan, teacher: User, *,
                    weak: dict[int, float] | None = None, level: float = 0.0, exams=("MID", "FINAL"), unmarked: int = 0) -> None:
        """Questions per CO and a mark for every student; `unmarked` students get no final marks."""
        enrollments = (await self.db.execute(
            select(StudentEnrollment).where(StudentEnrollment.section_offering_id == offering.id)
            .join(Student, Student.id == StudentEnrollment.student_id).order_by(Student.student_id_number)
        )).scalars().all()
        for exam in exams:
            for order, (co_id, full) in enumerate(plan[exam]):
                question = MarksheetQuestion(
                    organization_id=self.org_id, section_offering_id=offering.id, exam_type=exam,
                    label=f"{'M' if exam == 'MID' else 'F'}{order + 1}", max_marks=full,
                    course_outcome_id=co_id, order_index=order)
                self.db.add(question)
                await self.db.flush()
                skip = set(e.id for e in enrollments[-unmarked:]) if exam == "FINAL" and unmarked else set()
                for enrollment in enrollments:
                    if enrollment.id in skip:
                        continue
                    share = self.ability[enrollment.student_id] + level + self.rng.gauss(0, 0.09)
                    share -= (weak or {}).get(order, 0.0)
                    share = min(max(share, 0.0), 1.0)
                    self.db.add(MarksheetMark(
                        organization_id=self.org_id, question_id=question.id,
                        student_enrollment_id=enrollment.id, marks_obtained=_half(share * float(full)),
                        is_absent=False, entered_by_user_id=teacher.id))
        await self.db.commit()

    # ── workflow ──────────────────────────────────────────────────────────────

    async def submit(self, offering: SectionOffering, course: Course, teacher: User, note: str) -> None:
        """What the teacher's Submit on the course end report does."""
        sheet = MarksheetService(self.db)
        attainment = await sheet.get_attainment(offering.id, self.org_id)
        body = CourseEndReportSubmit(
            grade_distribution=await sheet.get_grade_distribution(offering.id, self.org_id),
            co_attainment={co.co_code: float(co.average_attainment_pct) for co in attainment.cos},
            unattained_co_explanations=[
                UnattainedCOExplanation(
                    co_code=co.co_code,
                    reason=(f"{co.students_above_threshold} of {co.total_students} students reached "
                            f"{attainment.threshold_co_score_pct}% on this outcome; the questions on "
                            "it came late in the semester and many answers stopped halfway."),
                    suggestion=("Two problem-solving tutorials on this outcome and an extra practice "
                                "set before the final next semester."),
                )
                for co in attainment.cos if not co.is_attained
            ],
            teacher_feedback=note,
            course_drive_link=(f"https://drive.google.com/drive/folders/demo-"
                               f"{course.code.lower()}-{offering.id.hex[:10]}"),
        )
        await ResultPublicationService(self.db).get_by_offering(offering.id, self.org_id)
        await CourseEndReportService(self.db).submit(offering.id, body, self.org_id, teacher.id)

    async def comment(self, pub_id: UUID, author: User, text: str) -> None:
        await ReviewCommentService(self.db).add_comment(
            self.org_id, "result_publication", pub_id, author.id, text)

    async def flow(self, offering: SectionOffering, course: Course, teacher: User, ml: User,
                   pc: User, stage: str, times: dict[str, datetime], *, reject: str | None = None,
                   ml_note: str | None = None, note: str = "", fix=None) -> None:
        """Take a section's result to `stage`: DRAFT, SUBMITTED, ML_APPROVED or PUBLISHED."""
        results = ResultPublicationService(self.db)
        pub = await results.get_by_offering(offering.id, self.org_id)
        self.timeline[pub.id] = times
        if stage == "DRAFT":
            return
        await self.submit(offering, course, teacher, note)
        if reject:
            await self.comment(pub.id, ml, reject)
            await results.reject_ml(offering.id, self.org_id, ml.id, reject, acting_user_id=ml.id)
            if fix is not None:
                await fix()
            await self.submit(offering, course, teacher,
                              note + " Resubmitted after correcting the CO mapping the module "
                                     "leader pointed out.")
        if stage == "SUBMITTED":
            return
        if ml_note:
            await self.comment(pub.id, ml, ml_note)
        await results.approve_ml(offering.id, self.org_id, ml.id, acting_user_id=ml.id)
        if stage == "ML_APPROVED":
            return
        await results.approve_pc(offering.id, self.org_id, pc.id)
        await results.publish(offering.id, self.org_id, pc.id)

    async def raise_po_gap_item(self, program: Program, gap_term: AcademicTerm,
                                next_term: AcademicTerm) -> None:
        """The IQAC raises a register item from the PO4 gap, plans it and reports it done."""
        gap = await _one(self.db, select(POAttainmentGap).join(
            ProgramOutcome, ProgramOutcome.id == POAttainmentGap.program_outcome_id).where(
            POAttainmentGap.program_id == program.id, POAttainmentGap.academic_term_id == gap_term.id,
            ProgramOutcome.code == "PO4"))
        director = await _one(self.db, select(User).where(User.email == f"iqac.director@{DOMAIN}"))
        owner = await _one(self.db, select(User).where(User.email == f"qa.cse@{DOMAIN}"))
        if gap is None or director is None:
            print("[skip] No PO4 gap or no IQAC Director (run seed_iqac_demo first): no register item")
            return
        access = IqacAccess(self.org_id, director.id, director.department_id, can_upload=True,
                            can_review=True, can_manage_framework=True, can_manage_plan=True,
                            can_approve_plan=True, can_manage_cqi=True, can_manage_surveys=True)
        register = CqiRegisterService(self.db)
        item = await register.raise_item(access, CqiItemCreate(
            title=f"PO4 below target in {program.acronym or program.title}, {gap_term.name}",
            description=(f"Attainment {gap.aggregate_attainment_pct}% against a target of "
                         f"{gap.threshold_pct}%. CO4 of CSE101, CSE102 and CSE103 (investigation of "
                         "problems) pulled it down in every section."),
            po_gap_id=gap.id, department_id=program.department_id,
            owner_user_id=owner.id if owner else None,
        ))
        await register.plan(
            access, item.id,
            root_cause=("The CO4 questions asked students to design and interpret an experiment, "
                        "but no lab or tutorial practised it before the final."),
            action_plan=("One guided investigation task per course in Summer 2026, marked with a "
                         "shared rubric; module leaders check the CO4 questions before each exam."),
            due=next_term.end_date,
        )
        doc = await _one(self.db, select(EvidenceDocument.id).where(
            EvidenceDocument.organization_id == self.org_id, EvidenceDocument.status == "VERIFIED",
        ).order_by(EvidenceDocument.created_at).limit(1))
        if doc is not None:
            await register.set_evidence(access, item.id, [doc])
            await register.implemented(access, item.id, "Investigation tasks ran in all three "
                                       "Summer 2026 courses; rubric and samples attached.")
        print(f"[+] Register item {item.ref} raised from the Spring 2026 PO4 gap")

    async def retime(self) -> None:
        """Set each step back to when it would have happened."""
        now = datetime.now(UTC)
        for pub_id, t in self.timeline.items():
            pub = await self.db.get(ResultPublication, pub_id)
            if pub is None:
                continue
            if pub.submitted_at and "submitted" in t:
                pub.submitted_at = t["submitted"]
            if pub.ml_approved_at and "ml" in t:
                pub.ml_approved_at = t["ml"]
            if pub.pc_approved_at and "pc" in t:
                pub.pc_approved_at = t["pc"]
            if pub.published_at and "published" in t:
                pub.published_at = t["published"]
            report = await _one(self.db, select(CourseEndReport).where(
                CourseEndReport.section_offering_id == pub.section_offering_id))
            if report is not None and report.submitted_at and "submitted" in t:
                report.submitted_at = t["submitted"]
            by_status = {"SUBMITTED": t.get("submitted"), "DRAFT": t.get("rejected"),
                         "ML_APPROVED": t.get("ml"), "PC_APPROVED": t.get("pc"),
                         "PUBLISHED": t.get("published")}
            for log in (await self.db.execute(select(AuditLog).where(
                    AuditLog.entity_id == pub_id))).scalars():
                when = by_status.get(log.after_status)
                if when:
                    log.created_at = when
            comments = (await self.db.execute(select(ReviewComment).where(
                ReviewComment.entity_id == pub_id).order_by(ReviewComment.created_at))).scalars().all()
            for comment, key in zip(comments, ["rejected" if "rejected" in t else "ml", "ml"]):
                if t.get(key):
                    comment.created_at = t[key] - timedelta(minutes=20)
            for notice in (await self.db.execute(select(Notification).where(
                    Notification.entity_id == pub_id))).scalars():
                kind = notice.notification_type
                when = (t.get("published") if "PUBLISH" in kind else t.get("pc") if "PC" in kind
                        else t.get("rejected") if "REJECT" in kind else t.get("ml") if "ML" in kind
                        else t.get("submitted"))
                if when:
                    notice.created_at = when
                    if now - when > timedelta(days=2):
                        notice.is_read, notice.read_at = True, when + timedelta(hours=3)
        await self.db.commit()


def _days(n: float, hour: int = 11) -> datetime:
    """A time n days ago, at a working hour (Dhaka is UTC+6)."""
    now = datetime.now(UTC)
    day = (now - timedelta(days=n)).replace(hour=hour - 6, minute=15, second=0, microsecond=0)
    return min(day, now - timedelta(hours=1))


def _past(end: date, offset: int, hour: int = 11) -> datetime:
    return datetime(end.year, end.month, end.day, hour - 6, 30, tzinfo=UTC) + timedelta(days=offset)


async def seed(org_id: UUID, password: str, sample_out: str | None) -> None:
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        org = await db.get(Organization, org_id)
        if org is None or not org.is_demo:
            sys.exit("Only runs on an organization flagged is_demo.")
        s = Showcase(db, org, password)

        courses = {c.code: c for c in (await db.execute(select(Course).where(
            Course.organization_id == org_id, Course.status == "ACTIVE"))).scalars()}
        need = ["CSE101", "CSE102", "CSE103", "CSE104", "CSE105", "CSE106", "CSE201", "CSE202",
                "CSE203", "CSE401", FYDP]
        missing = [c for c in need if c not in courses]
        if missing:
            sys.exit(f"Missing courses {missing}: run seed_demo_courses and seed_fydp_demo first.")
        outcome_curriculum = await _one(db, select(CourseOutcome.curriculum_id).where(
            CourseOutcome.course_id == courses[SHOWCASE].id).limit(1))
        curriculum = await db.get(Curriculum, outcome_curriculum)
        program = await db.get(Program, curriculum.program_id)
        if await _one(db, select(Batch.id).where(Batch.curriculum_id == curriculum.id,
                                                 Batch.name == "Batch 2026")):
            sys.exit("Batch 2026 already exists: the showcase was seeded before.")

        pc = await _one(db, select(User).where(User.email == f"coordinator@{DOMAIN}"))
        committee = await _one(db, select(User).where(User.email == f"fydp.committee@{DOMAIN}"))
        if pc is None or committee is None:
            sys.exit("coordinator@ or fydp.committee@ missing: run seed_authoring_demo and seed_fydp_demo.")

        teachers = []
        for i, (handle, name, title) in enumerate(TEACHERS):
            roles = ("Section Teacher", "Module Leader") if i in MODULE_LEADERS.values() else ("Section Teacher",)
            teachers.append(await s.user(f"{handle}@{DOMAIN}", name, designation=title, roles=roles,
                                         department_id=program.department_id,
                                         employee_id=f"DEMO-T{i + 1:02d}"))
        await db.commit()
        ml = {code: teachers[i] for code, i in MODULE_LEADERS.items()}

        spring = await s.term(SPRING, "COMPLETED")
        summer = await s.term(SUMMER, "COMPLETED")
        fall = await s.term(FALL, "ACTIVE")
        await db.commit()

        # ── Batch 2026: two finished semesters and the showcase ────────────────
        cohort = await s.batch(curriculum, "Batch 2026", 2026, date(2026, 1, 10),
                               {1: spring, 2: summer, 3: fall})
        sections = ["A", "B", "C", "D", "E"]
        students = await s.students(cohort, program.id, "26-CSE", sections, 30, 0.63)
        await db.commit()
        print(f"[+] Batch 2026: {sum(len(v) for v in students.values())} students in sections A–E")

        # CO4 (PO4 and PO8) is weak in Spring 2026, a PO gap the IQAC acts on, and
        # better in Summer 2026, which the automatic check then reports.
        past = [(spring, ["CSE101", "CSE102", "CSE103"], 0.34),
                (summer, ["CSE104", "CSE105", "CSE106"], 0.12)]
        t = 0
        for term, codes, co4 in past:
            for ci, code in enumerate(codes):
                course = courses[code]
                await s.module_leader(cohort, term, course, ml[code])
                plan = await s.plan(curriculum, course)
                for si, sec in enumerate(sections):
                    teacher = teachers[(t + si) % len(teachers)]
                    offering = await s.offer(curriculum, cohort, course, term, sec, teacher, students[sec])
                    weak = {3: co4}
                    if si % 2:
                        weak[(ci + si) % 3] = 0.22
                    await s.marks(offering, plan, teacher, weak=weak, level=0.02 * (ci - 1))
                    end = term.end_date
                    await s.flow(offering, course, teacher, ml[code], pc, "PUBLISHED", {
                        "submitted": _past(end, 6 + si), "ml": _past(end, 12 + si),
                        "pc": _past(end, 16), "published": _past(end, 17, 15)},
                        ml_note="Checked the CO mapping of every question and the grade spread. "
                                "Forwarding to the program coordinator.",
                        note=f"{course.code} section {sec}: the class was steady through the semester.")
                t += 3
                print(f"[+] {code} ({term.name}): 5 sections published")
            if term is spring:
                await s.raise_po_gap_item(program, spring, summer)

        # The showcase course, at every step of the workflow.
        course = courses[SHOWCASE]
        await s.module_leader(cohort, fall, course, ml[SHOWCASE])
        plan = await s.plan(curriculum, course)
        staff = {"A": teachers[1], "B": teachers[2], "C": teachers[6], "D": teachers[10], "E": teachers[5]}
        stages = {
            "A": ("PUBLISHED", {"submitted": _days(9), "ml": _days(7), "pc": _days(5, 10),
                                "published": _days(5, 12)}, None),
            "B": ("ML_APPROVED", {"submitted": _days(8), "rejected": _days(6),
                                  "ml": _days(2, 16)},
                  "Question F3 is mapped to CO2, but it asks students to design a greedy "
                  "algorithm and argue its correctness: that is CO3. Please correct the "
                  "mapping and resubmit."),
            "C": ("SUBMITTED", {"submitted": _days(1, 15)}, None),
            "D": ("SUBMITTED", {"submitted": _days(0.2, 10)}, None),
            "E": ("DRAFT", {}, None),
        }
        for si, sec in enumerate(sections):
            teacher = staff[sec]
            stage, times, reject = stages[sec]
            offering = await s.offer(curriculum, cohort, course, fall, sec, teacher, students[sec])
            await s.marks(offering, plan, teacher, weak={2: 0.26} if sec in "BD" else None,
                          level=0.0, unmarked=6 if sec == "E" else 0)
            fix = None
            if reject:
                # Submitted first with F3 on F2's outcome; the fix puts it back.
                f2, f3 = (await db.execute(select(MarksheetQuestion).where(
                    MarksheetQuestion.section_offering_id == offering.id,
                    MarksheetQuestion.label.in_(["F2", "F3"])).order_by(MarksheetQuestion.label)
                )).scalars().all()
                right = f3.course_outcome_id
                f3.course_outcome_id = f2.course_outcome_id
                await db.commit()

                async def fix(q=f3, co=right):
                    q.course_outcome_id = co
                    await db.commit()
            await s.flow(offering, course, teacher, ml[SHOWCASE], pc, stage, times, reject=reject, fix=fix,
                         ml_note=("Marks and CO mapping checked against the question paper; "
                                  "CO3 is weak in this section, see the end report."
                                  if stage in ("ML_APPROVED", "PUBLISHED") else None),
                         note=f"Section {sec} finished the syllabus; graph algorithms took longer "
                              "than planned.")
            print(f"[+] {SHOWCASE} section {sec}: {stage}")

        for code in ("CSE202", "CSE203"):
            course = courses[code]
            await s.module_leader(cohort, fall, course, ml[code])
            plan = await s.plan(curriculum, course)
            for si, sec in enumerate(sections):
                teacher = teachers[(si + (3 if code == "CSE202" else 7)) % len(teachers)]
                offering = await s.offer(curriculum, cohort, course, fall, sec, teacher, students[sec])
                await s.marks(offering, plan, teacher, exams=("MID",))
                await s.flow(offering, course, teacher, ml[code], pc, "DRAFT", {})
            print(f"[+] {code} (Fall 2026): mid-term marks entered")

        # ── Batch 2023: final year, CSE401 published and the FYDP ──────────────
        final_year = await s.batch(curriculum, "Batch 2023", 2023, date(2023, 1, 10),
                                   {7: summer, 8: fall})
        fy_sections = ["A", "B", "C"]
        fy_students = await s.students(final_year, program.id, "23-CSE", fy_sections, 16, 0.66)
        await db.commit()
        course = courses["CSE401"]
        await s.module_leader(final_year, summer, course, ml["CSE401"])
        plan = await s.plan(curriculum, course)
        for si, sec in enumerate(fy_sections):
            teacher = teachers[(si + 2) % len(teachers)]
            offering = await s.offer(curriculum, final_year, course, summer, sec, teacher, fy_students[sec])
            await s.marks(offering, plan, teacher, weak={1: 0.22} if si == 1 else None)
            end = summer.end_date
            await s.flow(offering, course, teacher, ml["CSE401"], pc, "PUBLISHED", {
                "submitted": _past(end, 7 + si), "ml": _past(end, 12), "pc": _past(end, 16),
                "published": _past(end, 17, 15)},
                ml_note="Checked; forwarding.", note=f"CSE401 section {sec} completed.")
        print("[+] CSE401 (Summer 2026, Batch 2023): 3 sections published")

        fydp = courses[FYDP]
        if not fydp.fydp_co_marks:
            fydp.fydp_co_marks = [
                {"code": f"CO{n}", "max_marks": m}
                for n, m in zip(range(1, 13), ["5", "5", "10", "10", "10", "5", "10", "10", "10",
                                              "5", "10", "10"])]
        await s.module_leader(final_year, fall, fydp, ml[FYDP])
        supervisors = {"A": teachers[11], "B": teachers[0], "C": teachers[9]}
        offerings = {}
        for sec in fy_sections:
            offerings[sec] = await s.offer(curriculum, final_year, fydp, fall, sec, supervisors[sec],
                                           fy_students[sec])
        importer = FydpMarksImportService(db)

        async def filled(section_id: UUID | None, only: set[str]) -> bytes:
            _name, data = await importer.template(org_id, committee.id, None, course_id=fydp.id,
                                                   term_id=fall.id, section_offering_id=section_id)
            book = load_workbook(io.BytesIO(data))
            sheet = book["FYDP marks"]
            header = [c.value for c in sheet[1]]
            numbers = {st.student_id_number: st for group in fy_students.values() for st in group}
            for row in sheet.iter_rows(min_row=2):
                if row[2].value not in only:
                    continue
                student = numbers[row[0].value]
                for cell, title in zip(row[3:], header[3:]):
                    full = float(title.split("(")[1].rstrip(")"))
                    share = min(max(s.ability[student.id] + 0.05 + s.rng.gauss(0, 0.08), 0.0), 1.0)
                    cell.value = float(_half(share * full))
            out = io.BytesIO()
            book.save(out)
            return out.getvalue()

        data = await filled(None, {"A", "B"})
        result = await importer.apply(data, "CSE499_Fall_2026_FYDP_marks.xlsx", org_id, committee.id,
                                      None, "all", course_id=fydp.id, term_id=fall.id,
                                      section_offering_id=None)
        print(f"[+] FYDP marks uploaded by the FYDP Committee: {result}")
        if sample_out:
            sample = await filled(offerings["C"].id, {"C"})
            with open(sample_out, "wb") as fh:
                fh.write(sample)
            print(f"[+] Sample upload for section C written to {sample_out}")
        await s.flow(offerings["A"], fydp, supervisors["A"], ml[FYDP], pc, "PUBLISHED", {
            "submitted": _days(6), "ml": _days(4), "pc": _days(3, 10), "published": _days(3, 12)},
            ml_note="FYDP marks checked against the board's sheets.",
            note="All groups in section A defended; two needed a second Pre-Defense.")
        await s.flow(offerings["B"], fydp, supervisors["B"], ml[FYDP], pc, "SUBMITTED",
                     {"submitted": _days(1, 12)}, note="Section B's final defense marks.")
        await s.flow(offerings["C"], fydp, supervisors["C"], ml[FYDP], pc, "DRAFT", {})
        print("[+] CSE499 FYDP (Fall 2026): A published, B submitted, C waiting for marks")

        # ── student logins ─────────────────────────────────────────────────────
        for email, student in ((f"student.a@{DOMAIN}", students["A"][0]),
                               (f"student.fydp@{DOMAIN}", fy_students["A"][0])):
            await s.user(email, student.full_name, roles=("Student",), student=student,
                         employee_id=student.student_id_number, program_id=program.id)
            print(f"[+] Student login {email} → {student.student_id_number} {student.full_name}")
        await db.commit()

        await s.retime()
        await db.execute(update(Notification).where(
            Notification.organization_id == org_id, Notification.created_at < datetime.now(UTC)
            - timedelta(days=30)).values(is_read=True))
        await db.commit()
        print("[ok] Showcase seeded")
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--org-id", type=UUID, required=True)
    parser.add_argument("--password", default="Demo@2026", help="Password for the accounts it adds")
    parser.add_argument("--fydp-sample-out", help="Write a filled FYDP marks file for section C here")
    args = parser.parse_args()
    asyncio.run(seed(args.org_id, args.password, args.fydp_sample_out))


if __name__ == "__main__":
    main()
