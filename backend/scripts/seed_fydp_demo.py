"""
Seed a synthetic FYDP (Final Year Design Project) picture into a DEMO organization.

Run (backend dir, venv active):
    python -m scripts.seed_fydp_demo --org-id <demo org id>

It drives the real FYDP service, so every group got where it is through the same
gates a real group passes. Six groups end up at different points of the guidebook's
progression: proposal, Title Defense (ready, and held back by the 40% rule), Phase-I,
Pre-Defense (held back by plagiarism) and completed. It also adds three synthetic
accounts (password Demo@2026): an internal evaluator, an external examiner and an
FYDP Committee member.

It also creates an FYDP course, CSE499 Final Year Design Project, with the guidebook's
COs and CO–PO map, and an offering of it (section FYDP-DEMO) for group 2, which holds
the demo student account, with the demo teacher as section teacher. Link group 2's
Title Defense to that offering, approve, compile, and push the results through
submit → approve → publish to see the marks in the student's results. Running the
script again on a seeded organization only adds that course and offering if missing.

Only runs on an organization flagged is_demo: it never touches real data.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.security import hash_password
from app.modules.assessment.models import Student, StudentEnrollment
from app.modules.curriculum.models import (
    AcademicTerm,
    Course,
    FacultyAssignment,
    Section,
    SectionOffering,
)
from app.modules.fydp import schemas as s
from app.modules.fydp.guidebook import GUIDEBOOK_V2_1 as R
from app.modules.fydp.models import FYDPAttempt, FYDPGroup, FYDPGroupMember
from app.modules.fydp.obe_link import apply_outcomes
from app.modules.fydp.service import Actor, FYDPService
from app.modules.iam.models import PasswordCredential, Role, User, UserRoleAssignment
from app.modules.org.models import Organization, Program

PASSWORD = "Demo@2026"
NEW_ACCOUNTS = [
    ("evaluator@demo.example.edu", "Demo Internal Evaluator", "DEMO0101", "Section Teacher"),
    ("external@demo.example.edu", "Demo External Examiner", "DEMO0102", "External Examiner"),
    ("fydp.committee@demo.example.edu", "Demo FYDP Committee", "DEMO0103", "FYDP Committee"),
]


async def _user(db: AsyncSession, org_id: UUID, email: str, name: str, emp: str, role: str) -> UUID:
    found = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if found:
        return found.id
    role_row = (
        await db.execute(select(Role).where(Role.organization_id == org_id, Role.name == role))
    ).scalar_one()
    user = User(organization_id=org_id, email=email, full_name=name, employee_id=emp,
                status="ACTIVE", designation=role)
    db.add(user)
    await db.flush()
    db.add(PasswordCredential(user_id=user.id, hashed_password=hash_password(PASSWORD),
                              must_change_password=False))
    db.add(UserRoleAssignment(user_id=user.id, role_id=role_row.id, scope_type="GLOBAL"))
    await db.commit()
    print(f"[+] {email} ({role})")
    return user.id


async def _term(db: AsyncSession, org_id: UUID, name: str, year: int, season: str,
                start: date) -> UUID:
    row = (
        await db.execute(
            select(AcademicTerm).where(
                AcademicTerm.organization_id == org_id, AcademicTerm.year == year,
                AcademicTerm.season == season,
            )
        )
    ).scalar_one_or_none()
    if row:
        return row.id
    term = AcademicTerm(organization_id=org_id, name=name, year=year, season=season,
                        start_date=start, end_date=start + timedelta(days=110), status="UPCOMING")
    db.add(term)
    await db.commit()
    return term.id


FYDP_COURSE = ("CSE499", "Final Year Design Project")


async def _results_offering(db: AsyncSession, actor: Actor, group_code: str) -> None:
    """An FYDP course of its own with an offering for one group, in its Title Defense term.

    The course carries exactly the guidebook's COs and CO–PO map, so the group's decided
    marks can be compiled into the offering and published to the students' results.
    """
    org_id = actor.org_id
    group = (await db.execute(select(FYDPGroup).where(
        FYDPGroup.organization_id == org_id, FYDPGroup.code == group_code,
    ))).scalar_one_or_none()
    if group is None:
        return
    members = list((await db.execute(
        select(Student).join(FYDPGroupMember, FYDPGroupMember.student_id == Student.id)
        .where(FYDPGroupMember.group_id == group.id, FYDPGroupMember.status == "ACTIVE")
        .order_by(Student.student_id_number)
    )).scalars())
    term_id = (await db.execute(
        select(FYDPAttempt.academic_term_id).where(
            FYDPAttempt.group_id == group.id, FYDPAttempt.checkpoint == "TITLE_DEFENSE",
        ).order_by(FYDPAttempt.attempt_no)
    )).scalars().first()
    if not members or term_id is None:
        return
    # Borrow the curriculum, batch and status from an offering the batch has that term.
    base = (await db.execute(
        select(SectionOffering, Course).join(Course, Course.id == SectionOffering.course_id)
        .where(
            SectionOffering.organization_id == org_id,
            SectionOffering.batch_id == members[0].batch_id,
            SectionOffering.academic_term_id == term_id,
        ).order_by((Course.course_type == "THESIS_DEFENSE").desc(), SectionOffering.created_at)
    )).first()
    if base is None:
        print(f"[skip] {group_code}'s batch has no course offering in its Title Defense term")
        return
    base_offering, base_course = base

    code, title = FYDP_COURSE
    course = (await db.execute(select(Course).where(
        Course.organization_id == org_id, Course.code == code,
    ))).scalar_one_or_none()
    if course is None:
        course = Course(
            organization_id=org_id, course_category_id=base_course.course_category_id,
            course_type="THESIS_DEFENSE", code=code, title=title, credits=6,
            description="Synthetic demo course for the FYDP guidebook (three phases, 100 marks).",
        )
        db.add(course)
        await db.flush()
    section = (await db.execute(select(Section).where(
        Section.organization_id == org_id, Section.name == "FYDP-DEMO",
    ))).scalar_one_or_none()
    if section is None:
        section = Section(organization_id=org_id, name="FYDP-DEMO")
        db.add(section)
        await db.flush()
    offering = (await db.execute(select(SectionOffering).where(
        SectionOffering.batch_id == base_offering.batch_id,
        SectionOffering.course_id == course.id,
        SectionOffering.academic_term_id == term_id, SectionOffering.section_id == section.id,
    ))).scalar_one_or_none()
    if offering is not None:
        print(f"[=] {code} section FYDP-DEMO already exists")
        return
    offering = SectionOffering(
        organization_id=org_id, curriculum_id=base_offering.curriculum_id,
        batch_id=base_offering.batch_id, course_id=course.id, academic_term_id=term_id,
        section_id=section.id, status=base_offering.status,
    )
    db.add(offering)
    await db.flush()
    for st in members:
        db.add(StudentEnrollment(
            organization_id=org_id, student_id=st.id, section_offering_id=offering.id,
        ))
    teacher = (await db.execute(
        select(User.id).where(User.email == "teacher@demo.example.edu")
    )).scalar_one()
    db.add(FacultyAssignment(
        section_offering_id=offering.id, user_id=teacher, role_in_course="SECTION_TEACHER",
    ))
    await db.commit()
    report = await apply_outcomes(db, actor, s.ApplyOutcomesRequest(
        curriculum_id=base_offering.curriculum_id, course_id=course.id))
    print(f"[ok] {code} {title}: guidebook COs created {len(report.cos_created)}, "
          f"PO links {report.po_mappings}, missing {report.missing_reference}")
    print(f"[ok] {code} section FYDP-DEMO for {group_code}: {len(members)} students enrolled, "
          "teacher@demo.example.edu as section teacher")


class Walker:
    """Moves a group through the checkpoints with the service, as the committee would."""

    def __init__(self, db: AsyncSession, actor: Actor, terms: list[UUID], boards: dict[str, UUID]):
        self.db, self.actor, self.terms, self.boards = db, actor, terms, boards
        self.svc = FYDPService(db)

    async def open_attempt(self, group_id: UUID) -> FYDPAttempt:
        return (
            await self.db.execute(
                select(FYDPAttempt).where(
                    FYDPAttempt.group_id == group_id, FYDPAttempt.outcome == "OPEN"
                )
            )
        ).scalar_one()

    async def deliverables(self, group: FYDPGroup, due: str, accept: bool = True) -> None:
        for phase in R.phases:
            for d in phase.deliverables:
                if d.due != due:
                    continue
                row = await self.svc.staff_submit_deliverable(
                    self.actor, group.id,
                    s.DeliverableSubmit(phase=phase.code, code=d.code,
                                        url=f"https://drive.example.edu/{group.code}/{d.code}"),
                )
                if accept:
                    await self.svc.review_deliverable(
                        self.actor, row.id, s.DeliverableReview(status="ACCEPTED")
                    )

    async def meetings(self, group: FYDPGroup, phase: str, n: int, start: date) -> None:
        items = R.phase(phase).monitoring_checklist
        for i in range(n):
            await self.svc.add_meeting(self.actor, group.id, s.MeetingCreate(
                phase=phase, met_on=start + timedelta(days=14 * i),
                checklist=[s.MeetingChecklistItem(item=x, done=(i > 0 or j < 3))
                           for j, x in enumerate(items)],
                notes="Scope and literature reviewed; next steps agreed." if i == 0 else None,
            ))

    async def marks(self, attempt: FYDPAttempt, students: list[UUID], phase: str,
                    fractions: list[tuple[float, float]]) -> None:
        entries = []
        for sid, (sup, exam) in zip(students, fractions, strict=True):
            for co in R.phase(phase).cos:
                for role, frac in (("SUPERVISOR", sup), ("EXAMINER", exam)):
                    value = (co.marks * Decimal(str(frac)) * 4).to_integral_value() / 4
                    entries.append(s.MarkEntry(student_id=sid, evaluator_role=role,
                                               co_code=co.co, marks=value))
        await self.svc.upsert_marks(self.actor, attempt.id, s.MarksUpsert(entries=entries))

    async def setup(self, attempt: FYDPAttempt, term: int) -> FYDPAttempt:
        return await self.svc.update_attempt(self.actor, attempt.id, s.AttemptUpdate(
            academic_term_id=self.terms[term],
            board_id=self.boards.get(attempt.checkpoint),
        ))

    async def decide(self, attempt: FYDPAttempt, approve: bool, note: str | None = None,
                     next_term: int | None = None) -> None:
        await self.svc.decide(self.actor, attempt.id, s.DecisionRequest(
            decision="APPROVE" if approve else "REJECT", note=note,
            next_academic_term_id=self.terms[next_term] if next_term is not None else None,
        ))

    # ── whole checkpoints ──

    async def pass_proposal(self, g: FYDPGroup) -> None:
        await self.deliverables(g, "PROPOSAL")
        await self.decide(await self.open_attempt(g.id), True, "Proposal approved.")

    async def ready_title_defense(self, g, students, fractions) -> FYDPAttempt:
        a = await self.setup(await self.open_attempt(g.id), 0)
        await self.deliverables(g, "TITLE_DEFENSE")
        await self.meetings(g, "TITLE_DEFENSE", 2, date(2026, 2, 2))
        await self.svc.recommend(self.actor, a.id)
        await self.marks(a, students, "TITLE_DEFENSE", fractions)
        return a

    async def ready_phase_i(self, g, students, fractions, meetings=2) -> FYDPAttempt:
        a = await self.setup(await self.open_attempt(g.id), 1)
        await self.deliverables(g, "PHASE_I")
        await self.meetings(g, "PHASE_I", meetings, date(2026, 5, 20))
        if fractions:
            await self.marks(a, students, "PHASE_I", fractions)
        return a

    async def ready_pre_defense(self, g, plagiarism: str, ai: str) -> FYDPAttempt:
        a = await self.setup(await self.open_attempt(g.id), 2)
        await self.deliverables(g, "PRE_DEFENSE")
        await self.meetings(g, "PHASE_II", 2, date(2026, 9, 15))
        await self.svc.recommend(self.actor, a.id)
        await self.svc.upsert_readiness(self.actor, a.id, s.ReadinessUpsert(
            checklist={item: True for item in R.readiness_checklist},
            plagiarism_pct=Decimal(plagiarism), ai_content_pct=Decimal(ai),
            report_url=f"https://similarity.example.edu/report/{g.code}",
        ))
        return a


async def seed(org_id: UUID) -> None:
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with session_factory() as db:
        org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one()
        if not org.is_demo:
            sys.exit(f"{org.name} is not a demo organization; refusing to add synthetic data.")
        if (await db.execute(select(FYDPGroup.id).where(
            FYDPGroup.organization_id == org_id, FYDPGroup.code.like("DEMO-FYDP-%")
        ))).first():
            print("[=] FYDP demo groups already exist.")
            admin_id = (await db.execute(
                select(User.id).where(User.email == "admin@demo.example.edu")
            )).scalar_one()
            await _results_offering(db, Actor(
                user_id=admin_id, org_id=org_id, is_super_admin=True,
                permissions=frozenset(), program_ids=None,
            ), "DEMO-FYDP-02")
            return

        admin = (await db.execute(
            select(User).where(User.email == "admin@demo.example.edu")
        )).scalar_one()
        teacher = (await db.execute(
            select(User.id).where(User.email == "teacher@demo.example.edu")
        )).scalar_one()
        coordinator = (await db.execute(
            select(User.id).where(User.email == "coordinator@demo.example.edu")
        )).scalar_one()
        evaluator = await _user(db, org_id, *NEW_ACCOUNTS[0])
        external = await _user(db, org_id, *NEW_ACCOUNTS[1])
        await _user(db, org_id, *NEW_ACCOUNTS[2])

        actor = Actor(user_id=admin.id, org_id=org_id, is_super_admin=True,
                      permissions=frozenset(), program_ids=None)
        svc = FYDPService(db)
        program = (await db.execute(
            select(Program).where(Program.organization_id == org_id).order_by(Program.created_at)
        )).scalars().first()
        terms = [
            await _term(db, org_id, "Spring 2026", 2026, "SPRING", date(2026, 1, 10)),
            await _term(db, org_id, "Summer 2026", 2026, "SUMMER", date(2026, 5, 1)),
            await _term(db, org_id, "Fall 2026", 2026, "FALL", date(2026, 9, 1)),
        ]
        students = list((await db.execute(
            select(Student.id).where(Student.organization_id == org_id, Student.status == "ACTIVE")
            .order_by(Student.student_id_number).limit(14)
        )).scalars())
        if len(students) < 14:
            sys.exit("The demo organization needs at least 14 students; run seed_demo_courses first.")
        # The demo student account sits in group 2, so its "My FYDP" page has something to show.
        linked = (await db.execute(
            select(User.linked_student_id).where(User.email == "student@demo.example.edu")
        )).scalar_one_or_none()
        if linked:
            if linked in students:
                students.remove(linked)
            students.insert(2, linked)
            students = students[:14]

        boards: dict[str, UUID] = {}
        for checkpoint, name, term, members in (
            ("TITLE_DEFENSE", "Title Defense Board A", 0,
             [(coordinator, "CHAIR"), (evaluator, "INTERNAL_EVALUATOR")]),
            ("PHASE_I", "Phase-I Board A", 1,
             [(coordinator, "CHAIR"), (evaluator, "INTERNAL_EVALUATOR")]),
            ("PRE_DEFENSE", "Pre-Defense Board", 2,
             [(coordinator, "CHAIR"), (evaluator, "INTERNAL_EVALUATOR")]),
            ("FINAL_DEFENSE", "Final Defense Board", 2,
             [(coordinator, "CHAIR"), (evaluator, "INTERNAL_EVALUATOR"),
              (external, "EXTERNAL_EXAMINER")]),
        ):
            board = await svc.create_board(actor, s.BoardCreate(
                program_id=program.id, checkpoint=checkpoint, name=name,
                academic_term_id=terms[term], venue="Room 701",
                members=[s.BoardMemberIn(user_id=u, member_role=r) for u, r in members],
            ))
            boards[checkpoint] = board.id
        walker = Walker(db, actor, terms, boards)

        async def group(n: int, title: str, problem: str, members: list[UUID]) -> FYDPGroup:
            return await svc.create_group(actor, s.GroupCreate(
                program_id=program.id, code=f"DEMO-FYDP-{n:02d}", title=title,
                problem_statement=problem, supervisor_user_id=teacher,
                academic_term_id=terms[0], student_ids=members,
            ))

        # 1 · Proposal submitted, waiting for the supervisor to accept the form.
        g1 = await group(1, "Low-cost air quality monitoring for city schools",
                         "Classrooms near main roads have no air-quality data to act on.",
                         students[0:2])
        await walker.deliverables(g1, "PROPOSAL", accept=False)

        # 2 · Title Defense: every condition met, ready for the board's decision.
        g2 = await group(2, "Bangla speech-to-text for rural health workers",
                         "Field workers record visits by hand; transcription would save hours.",
                         students[2:4])
        await walker.pass_proposal(g2)
        await walker.ready_title_defense(g2, students[2:4], [(0.8, 0.7), (0.7, 0.6)])

        # 3 · Title Defense: held back — one student is under 40%.
        g3 = await group(3, "Crop disease detection from smartphone photos",
                         "Farmers lack fast diagnosis of rice and potato leaf disease.",
                         students[4:6])
        await walker.pass_proposal(g3)
        await walker.ready_title_defense(g3, students[4:6], [(0.7, 0.6), (0.35, 0.3)])

        # 4 · Phase-I in progress (Title Defense needed a revision first).
        g4 = await group(4, "Indoor navigation for visually impaired students",
                         "Campus buildings have no accessible indoor wayfinding.",
                         students[6:8])
        await walker.pass_proposal(g4)
        td = await walker.ready_title_defense(g4, students[6:8], [(0.4, 0.3), (0.45, 0.3)])
        await walker.decide(td, False, "Narrow the scope to one building; deepen the literature review.")
        td2 = await walker.open_attempt(g4.id)
        await walker.svc.recommend(actor, td2.id)
        await walker.marks(td2, students[6:8], "TITLE_DEFENSE", [(0.8, 0.7), (0.75, 0.7)])
        await walker.decide(td2, True, "Revised proposal accepted.", next_term=1)
        await walker.ready_phase_i(g4, students[6:8], None, meetings=1)

        # 5 · Pre-Defense: held back — similarity is over the 30% limit.
        g5 = await group(5, "Fraud detection for mobile financial services",
                         "Agent-level fraud in mobile money is caught weeks late.",
                         students[8:11])
        await walker.pass_proposal(g5)
        td = await walker.ready_title_defense(g5, students[8:11],
                                              [(0.8, 0.7), (0.75, 0.75), (0.7, 0.65)])
        await walker.decide(td, True, next_term=1)
        p1 = await walker.ready_phase_i(g5, students[8:11],
                                        [(0.75, 0.7), (0.8, 0.7), (0.7, 0.6)])
        await walker.decide(p1, True, next_term=2)
        await walker.ready_pre_defense(g5, plagiarism="34", ai="12")

        # 6 · Completed: through every board, external examiner included.
        g6 = await group(6, "Flood early-warning sensor network",
                         "River communities get flood warnings too late to move livestock.",
                         students[11:14])
        await walker.pass_proposal(g6)
        td = await walker.ready_title_defense(g6, students[11:14],
                                              [(0.9, 0.8), (0.85, 0.8), (0.8, 0.75)])
        await walker.decide(td, True, next_term=1)
        p1 = await walker.ready_phase_i(g6, students[11:14],
                                        [(0.85, 0.8), (0.8, 0.75), (0.8, 0.8)])
        await walker.decide(p1, True, next_term=2)
        pre = await walker.ready_pre_defense(g6, plagiarism="14", ai="8")
        await walker.decide(pre, True, "Cleared for the Final Defense.")
        final = await walker.setup(await walker.open_attempt(g6.id), 2)
        await walker.deliverables(g6, "FINAL_DEFENSE")
        await walker.marks(final, students[11:14], "PHASE_II",
                           [(0.85, 0.8), (0.8, 0.8), (0.8, 0.75)])
        await walker.decide(final, True, "Strong demonstration; publish the field results.")
        await svc.add_research_output(actor, g6.id, s.ResearchOutputCreate(
            kind="CONFERENCE", title="Low-power LoRa sensing for flash-flood warning",
            venue="International Conference on Computer and Information Technology",
            status="SUBMITTED",
        ))

        print("[ok] 6 FYDP demo groups seeded (DEMO-FYDP-01 … 06)")
        # An FYDP course with the guidebook's COs, and an offering for group 2's marks.
        await _results_offering(db, actor, "DEMO-FYDP-02")
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org-id", required=True, type=UUID)
    asyncio.run(seed(parser.parse_args().org_id))


if __name__ == "__main__":
    main()
