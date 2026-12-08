"""
Seed a synthetic IQAC picture into a DEMO organization: the BAC standards, IQAC accounts
and an evidence repository at different stages of review.

Run (backend dir, venv active):
    python -m scripts.seed_iqac_demo --org-id <demo org id> [--no-upload]

It installs the BAC framework (if missing), adds a second department (EEE) and five
synthetic accounts (password Demo@2026): an IQAC Director, an IQAC Officer, a QA focal
person for CSE and one for EEE, and an External Reviewer. Then it uploads about thirty
generated one-page PDFs through the real IQAC service, so versions, links, reviews and
the audit trail are what a real upload would leave: most verified, some waiting for
review, two rejected with a reason, one expired and one about to expire. It also writes
this year's approved work plan, two IQAC committee meetings (one held, its minutes filed
as evidence; one upcoming) and a CQI register with items at every stage, including one
whose first action was reviewed as not effective. Finally it adds three stakeholder
surveys: a student survey open with synthetic answers (library e-resources rated low, as
CQI-005 records), an employer survey closed with its results filed, and an alumni draft.

The PDFs are generated here and say they are synthetic; they are stored in Cloudinary
(folder "iqac"), unless --no-upload is given, in which case nothing leaves the machine
and the documents can't be opened. Evidence is only seeded into an organization that
has none yet, the work plan only if there is none for 2026-2027, and the meetings and
register only if the organization has no meetings yet, the surveys only if it has none. Only runs on an
organization flagged is_demo: it never touches real data.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.main  # noqa: F401  (registers every model)
from app.core.config import settings
from app.core.security import hash_password
from app.modules.iam.models import PasswordCredential, Role, User, UserRoleAssignment
from app.modules.iqac import bac
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.cqi_register import CqiRegisterService, MeetingService
from app.modules.iqac.models import (
    EvidenceDocument,
    Meeting,
    QualityCriterion,
    QualityFramework,
    QualityStandard,
    Survey,
    SurveyResponse,
    WorkPlan,
)
from app.modules.iqac.pdf import text_pdf
from app.modules.iqac.schemas import (
    ActivityCreate,
    CqiItemCreate,
    MeetingCreate,
    MeetingUpdate,
    PlanCreate,
    SurveyCreate,
)
from app.modules.iqac.service import IqacService, install_bac_framework
from app.modules.iqac.surveys import SurveyService
from app.modules.iqac.workplan import WorkPlanService
from app.modules.org.models import Department, Organization

PASSWORD = "Demo@2026"
YEAR = "2025-2026"


@dataclass(frozen=True)
class Doc:
    title: str
    type: str
    dept: str | None  # department short name; None: institution-wide
    criteria: tuple[str, ...]
    state: str = "VERIFIED"  # VERIFIED | PENDING | REJECTED
    reason: str | None = None
    valid_days: int | None = None  # valid_until = today + days (negative: expired)
    versions: int = 1


DOCS: tuple[Doc, ...] = (
    Doc("Vision, mission and objectives of the university", "POLICY", None, ("1-1", "4-3")),
    Doc("Strategic Plan 2024–2028", "PLAN", None, ("1-2",)),
    Doc("Policy on prevention of sexual harassment", "POLICY", None, ("1-3",), valid_days=30),
    Doc("Academic calendar 2025–2026", "NOTICE", None, ("1-4",)),
    Doc("Class size policy", "POLICY", None, ("1-5", "8-1"), state="PENDING"),
    Doc("Student information system: overview", "REPORT", None, ("1-6",)),
    Doc("Organogram and terms of reference of academic bodies", "RECORD", None, ("2-1",)),
    Doc("Community engagement report 2025", "REPORT", None, ("2-2",)),
    Doc("Faculty recruitment policy", "POLICY", None, ("3-1", "7-1")),
    Doc("Code of conduct for students, faculty and staff", "POLICY", None, ("3-2",)),
    Doc("Admission policy and eligibility criteria", "POLICY", None, ("3-3", "6-1")),
    Doc("Student handbook 2025", "REPORT", None, ("3-4", "5-7")),
    Doc("Student grievance redress procedure", "POLICY", None, ("3-6",), state="REJECTED",
        reason="This is the draft; upload the procedure as approved by the Syndicate."),
    Doc("CSE curriculum committee minutes: stakeholder workshop", "MINUTES", "CSE",
        ("4-1", "4-2")),
    Doc("CSE PLO–course mapping matrix", "RECORD", "CSE", ("4-6", "5-8")),
    Doc("CSE graduate profile and NQF mapping", "REPORT", "CSE", ("4-4", "4-5"),
        state="PENDING"),
    Doc("CSE sample course files (CSE101, CSE205)", "RECORD", "CSE", ("4-8", "5-2"),
        versions=2),
    Doc("Industrial attachment guidelines", "POLICY", "CSE", ("4-9",)),
    Doc("Final exam moderation committee minutes, Fall 2025", "MINUTES", "CSE", ("5-6",)),
    Doc("Assessment schemes published to students, Fall 2025", "NOTICE", "CSE", ("5-4",)),
    Doc("Make-up class register, Fall 2025", "RECORD", "EEE", ("5-3",), state="PENDING"),
    Doc("Orientation programme for new students, Spring 2026", "REPORT", None, ("6-4",)),
    Doc("Academic advising assignments and follow-up", "RECORD", "CSE", ("6-5", "6-9")),
    Doc("Alumni association constitution", "POLICY", None, ("6-6",), valid_days=-45),
    Doc("Clubs and co-curricular activities report", "REPORT", None, ("6-7",)),
    Doc("Faculty development and study leave policy", "POLICY", None, ("7-3", "7-4")),
    Doc("Workload distribution policy", "POLICY", None, ("7-6",), state="PENDING"),
    Doc("Library holdings and e-resources report 2025", "REPORT", None, ("8-2",)),
    Doc("EEE laboratory equipment inventory", "RECORD", "EEE", ("8-4",), state="REJECTED",
        reason="The inventory is from 2021; upload the current one."),
    Doc("Research policy and research grant allocation", "POLICY", None, ("9-1", "9-3")),
    Doc("IQAC committee notice and meeting minutes", "MINUTES", None, ("10-1",)),
    Doc("Stakeholder survey results 2025", "SURVEY", None, ("10-2",), state="PENDING"),
    Doc("Industry advisory board minutes", "MINUTES", "CSE", ("10-4", "4-1")),
    Doc("Annual quality assurance report 2024–2025", "REPORT", None, ("10-5",)),
)


PLAN_YEAR = "2026-2027"


@dataclass(frozen=True)
class Act:
    title: str
    owner: str  # director | officer | CSE | EEE (the department's QA focal person)
    dept: str | None
    due: str
    criteria: tuple[str, ...]
    status: str = "PLANNED"
    note: str | None = None
    proof: tuple[str, ...] = ()  # evidence document titles
    details: str | None = None


ACTIVITIES: tuple[Act, ...] = (
    Act("Hold the IQAC quarterly meeting (Q1)", "officer", None, "2026-09-30", ("10-1",),
        "DONE", "Minutes circulated to all departments",
        ("IQAC committee notice and meeting minutes",)),
    Act("Run the orientation programme for new students", "officer", None, "2026-10-15",
        ("6-4",), "DONE", "Held over two days; 410 new students attended",
        ("Orientation programme for new students, Spring 2026",)),
    Act("Moderate the Fall 2026 final exam questions", "CSE", "CSE", "2026-11-30", ("5-6",),
        "DONE", "All 38 question papers moderated",
        ("Final exam moderation committee minutes, Fall 2025",)),
    Act("Run the stakeholder survey 2026", "officer", None, "2027-01-31", ("10-2",),
        "IN_PROGRESS", "Survey forms approved; 140 responses so far",
        ("Stakeholder survey results 2025",),
        "Students, alumni, employers and faculty; results go to the program committees."),
    Act("Get the class size policy approved by the Academic Council", "director", None,
        "2026-12-20", ("1-5", "8-1"), "IN_PROGRESS", "On the agenda of the next council meeting"),
    Act("Map the CSE graduate profile to the NQF", "CSE", "CSE", "2027-02-28", ("4-4", "4-5"),
        "IN_PROGRESS", "Draft mapping shared with the curriculum committee"),
    Act("Re-approve the student grievance procedure", "officer", None, "2026-11-15", ("3-6",),
        "IN_PROGRESS", "Draft returned by the Syndicate with comments"),
    Act("Update the EEE laboratory inventory", "EEE", "EEE", "2026-11-30", ("8-4",)),
    Act("Renew the alumni association's constitution", "officer", None, "2026-12-01", ("6-6",)),
    Act("Adopt a policy for international students", "director", None, "2027-03-31", ("6-2",)),
    Act("Write the workload distribution policy", "officer", None, "2027-03-15", ("7-6",)),
    Act("Benchmark CSE against two peer programs", "CSE", "CSE", "2027-04-30", ("10-3",)),
    Act("Sign research collaboration MoUs with industry", "director", None, "2027-05-31",
        ("9-2",)),
    Act("Train faculty on outcome-based assessment", "EEE", "EEE", "2027-02-15",
        ("5-1", "7-4")),
    Act("Prepare the AQAR 2025-2026", "officer", None, "2027-06-30", ("10-5",)),
    Act("Separate library satisfaction survey", "officer", None, "2027-03-31", ("8-2",),
        "CANCELLED", "Merged into the stakeholder survey 2026"),
)


# ── Generated documents ───────────────────────────────────────────────────────

def _document_pdf(doc: Doc, dept_name: str | None, criteria: list[QualityCriterion],
                  version: int) -> bytes:
    lines = [
        doc.title.replace("–", "-"),
        "Demo University" + (f" - {dept_name}" if dept_name else ""),
        f"Academic year {YEAR}" + (f" - version {version}" if version > 1 else ""),
        "",
        "SYNTHETIC DOCUMENT generated for the Obelytics IQAC demonstration.",
        "It describes no real institution, person or decision.",
        "",
        "Submitted as evidence for:",
    ]
    for c in criteria:
        lines.append(f"  BAC {c.code}  {c.title[:80]}")
        if c.guidance:
            lines.append(f"      expected: {c.guidance[:80]}")
    lines += ["", "Approved by: [synthetic signatory]", f"Date: {date.today().isoformat()}"]
    return text_pdf(lines[0], lines[1:])


# ── Seeding ───────────────────────────────────────────────────────────────────

async def _user(db: AsyncSession, org_id: UUID, email: str, name: str, emp: str, role: str,
                department_id: UUID | None = None) -> User:
    found = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if found:
        return found
    role_row = (await db.execute(
        select(Role).where(Role.organization_id == org_id, Role.name == role)
    )).scalar_one()
    user = User(organization_id=org_id, email=email, full_name=name, employee_id=emp,
                status="ACTIVE", designation=role, department_id=department_id)
    db.add(user)
    await db.flush()
    db.add(PasswordCredential(user_id=user.id, hashed_password=hash_password(PASSWORD),
                              must_change_password=False))
    db.add(UserRoleAssignment(user_id=user.id, role_id=role_row.id, scope_type="GLOBAL"))
    await db.commit()
    print(f"  account {email} ({role})")
    return user


async def _department(db: AsyncSession, org_id: UUID, name: str, short: str) -> Department:
    found = (await db.execute(select(Department).where(
        Department.organization_id == org_id, Department.short_name == short,
        Department.status == "ACTIVE",
    ))).scalar_one_or_none()
    if found:
        return found
    dept = Department(organization_id=org_id, name=name, short_name=short)
    db.add(dept)
    await db.commit()
    print(f"  department {short}")
    return dept


def _access(user: User, org_id: UUID, review: bool) -> IqacAccess:
    return IqacAccess(org_id, user.id, user.department_id, can_upload=True, can_review=review,
                      can_manage_framework=review, can_manage_plan=review,
                      can_approve_plan=review, can_manage_cqi=review,
                      can_manage_surveys=review)


async def seed(org_id: UUID, upload: bool) -> None:
    if not upload:
        from app.core import storage

        async def _skip(*args, **kwargs):
            return None

        storage.put_object = _skip

    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with session_factory() as db:
        org = await db.get(Organization, org_id)
        if org is None:
            sys.exit(f"No organization {org_id}")
        if not getattr(org, "is_demo", False):
            sys.exit(f"{org.name} is not a demo organization; refusing to seed it")
        print(f"Seeding IQAC demo into {org.name}")

        fw = (await db.execute(select(QualityFramework).where(
            QualityFramework.organization_id == org_id, QualityFramework.code == bac.CODE,
        ))).scalar_one_or_none()
        if fw is None:
            fw = await install_bac_framework(db, org_id)
            await db.commit()
            print(f"  installed {bac.CODE}: {len(bac.STANDARDS)} standards, "
                  f"{bac.criteria_count()} criteria")

        cse = (await db.execute(select(Department).where(
            Department.organization_id == org_id, Department.short_name == "CSE",
        ))).scalars().first()
        if cse is None:
            cse = await _department(db, org_id, "Department of Computer Science and Engineering",
                                    "CSE")
        eee = await _department(db, org_id, "Department of Electrical and Electronic Engineering",
                                "EEE")
        departments = {"CSE": cse, "EEE": eee}

        director = await _user(db, org_id, "iqac.director@demo.example.edu",
                               "Demo IQAC Director", "DEMO0201", "IQAC Director")
        officer = await _user(db, org_id, "iqac.officer@demo.example.edu",
                              "Demo IQAC Officer", "DEMO0202", "IQAC Officer")
        focal = {
            "CSE": await _user(db, org_id, "qa.cse@demo.example.edu", "Demo CSE QA Focal Person",
                               "DEMO0203", "Department QA Focal Person", cse.id),
            "EEE": await _user(db, org_id, "qa.eee@demo.example.edu", "Demo EEE QA Focal Person",
                               "DEMO0204", "Department QA Focal Person", eee.id),
        }
        await _user(db, org_id, "reviewer@demo.example.edu", "Demo External Reviewer",
                    "DEMO0205", "External Reviewer")

        criteria = {
            c.code: c
            for c in (await db.execute(
                select(QualityCriterion)
                .join(QualityStandard, QualityStandard.id == QualityCriterion.standard_id)
                .where(QualityStandard.framework_id == fw.id)
            )).scalars()
        }
        existing = await db.scalar(select(func.count(EvidenceDocument.id)).where(
            EvidenceDocument.organization_id == org_id))
        if existing:
            print(f"  {existing} evidence documents already present; not adding more")
        else:
            await _seed_evidence(db, org_id, departments, director, officer, focal, criteria)

        people = {"director": director, "officer": officer, "CSE": focal["CSE"],
                  "EEE": focal["EEE"]}
        await _seed_plan(db, org_id, departments, people, criteria, fw.id)
        await _seed_register(db, org_id, departments, people, criteria)
        await _seed_surveys(db, org_id, people, criteria)

        summary = await IqacService(db).framework_detail(
            _access(director, org_id, review=True), fw.id
        )
        print(f"Done: {summary.met}/{summary.criteria} BAC criteria met "
              f"({summary.readiness_pct}%), {summary.pending} in review, "
              f"{summary.expired} expired, {summary.missing} missing, "
              f"{summary.unplanned_gaps} gaps with no activity planned.")
    await engine.dispose()


async def _seed_evidence(db, org_id, departments, director, officer, focal, criteria) -> None:
    """The evidence repository: uploads, versions and reviews through the real service."""
    service = IqacService(db)
    today = date.today()
    for doc in DOCS:
        dept = departments.get(doc.dept) if doc.dept else None
        uploader = focal[doc.dept] if doc.dept else officer
        reviewer = officer if doc.dept else director
        up_access = _access(uploader, org_id, review=uploader is officer)
        linked = [criteria[code] for code in doc.criteria]
        body = _document_pdf(doc, dept.name if dept else None, linked, 1)
        filename = doc.title.lower().replace(" ", "-").replace(":", "").replace(",", "")
        filename = "".join(ch for ch in filename if ch.isalnum() or ch in "-()")[:60] + ".pdf"
        detail = await service.upload(
            up_access, filename=filename, content_type="application/pdf", body=body,
            title=doc.title, document_type=doc.type,
            description="Synthetic demo document.",
            department_id=dept.id if dept else None, academic_year=YEAR,
            valid_until=today + timedelta(days=doc.valid_days)
            if doc.valid_days is not None else None,
            criterion_ids=[c.id for c in linked],
        )
        review_access = _access(reviewer, org_id, review=True)
        for version in range(2, doc.versions + 1):
            # The earlier version was verified, then the department replaced it.
            await service.verify(review_access, detail.id, None)
            detail = await service.add_version(
                up_access, detail.id, filename=filename.replace(".pdf", f"-v{version}.pdf"),
                content_type="application/pdf",
                body=_document_pdf(doc, dept.name if dept else None, linked, version),
                note="Updated for Spring 2026",
            )
        if doc.state == "VERIFIED":
            await service.verify(review_access, detail.id, "Checked against the original")
        elif doc.state == "REJECTED":
            await service.reject(review_access, detail.id, doc.reason or "Not acceptable")
        print(f"  {doc.state:<9} {doc.title}")


async def _seed_plan(db, org_id, departments, people, criteria, framework_id) -> None:
    """This year's approved work plan, some of it done, some late, most still ahead."""
    existing = await db.scalar(select(WorkPlan.id).where(
        WorkPlan.organization_id == org_id, WorkPlan.academic_year == PLAN_YEAR))
    if existing:
        print(f"  work plan {PLAN_YEAR} already present; not adding it again")
        return
    service = WorkPlanService(db)
    director = _access(people["director"], org_id, review=True)
    plan = await service.create_plan(director, PlanCreate(
        title=f"IQAC Annual Plan {PLAN_YEAR}", academic_year=PLAN_YEAR,
        description="Close the BAC evidence gaps before the self-assessment, keep stakeholder "
                    "feedback flowing and publish the AQAR on time.",
    ))
    documents = {
        d.title: d.id
        for d in (await db.execute(select(EvidenceDocument).where(
            EvidenceDocument.organization_id == org_id))).scalars()
    }
    created = []
    for act in ACTIVITIES:
        dept = departments.get(act.dept) if act.dept else None
        detail = await service.add_activity(director, plan.id, ActivityCreate(
            title=act.title, description=act.details, department_id=dept.id if dept else None,
            owner_user_id=people[act.owner].id, due_date=date.fromisoformat(act.due),
            criterion_ids=[criteria[c].id for c in act.criteria],
        ))
        created.append((act, detail.id))
    await service.approve_plan(director, plan.id)
    for act, activity_id in created:
        owner = people[act.owner]
        access = _access(owner, org_id, review=act.owner in ("director", "officer"))
        if act.proof:
            await service.set_evidence(access, activity_id, [documents[t] for t in act.proof])
        if act.status != "PLANNED":
            await service.report_progress(access, activity_id, act.status, act.note)
        print(f"  {act.status:<11} {act.title}")
    print(f"  work plan {PLAN_YEAR}: {len(ACTIVITIES)} activities, approved")


# ── CQI register and meetings ────────────────────────────────────────────────

@dataclass(frozen=True)
class Item:
    title: str
    source: str  # MEETING items are decisions of the first committee meeting
    owner: str  # director | officer | CSE | EEE
    dept: str | None
    due: str
    criteria: tuple[str, ...]
    # IDENTIFIED | PLANNED | IMPLEMENTED | CLOSED | DROPPED | RETRIED (closed in cycle 2)
    stage: str
    cycles: tuple[tuple[str, str, str, str], ...] = ()  # root cause, action, proof, review
    proof_existing: str | None = None  # an evidence document already in the vault
    reason: str | None = None  # why it was dropped
    details: str | None = None


ITEMS: tuple[Item, ...] = (
    Item("Check every course file before the semester ends", "MEETING", "CSE", "CSE",
         "2026-11-30", ("4-8", "5-2"), "RETRIED", (
             ("Course files are compiled only when an accreditation visit is announced",
              "The CSE QA focal person checks every course file in week 12 against a checklist",
              "CSE course file checklist, week 12 (Fall 2026)",
              "Spot check in week 14: 6 of 40 files lacked the CO attainment sheet"),
             ("The checklist left out the CO attainment sheet, so teachers did not know it "
              "was required",
              "Add the attainment sheet to the checklist; teachers export it from the marksheet",
              "CSE course file re-check, week 15 (Fall 2026)",
              "Re-check of all 40 files: every file complete, attainment sheets included"),
         )),
    Item("Publish assessment schemes to students in the first week", "MEETING", "EEE", "EEE",
         "2027-01-15", ("5-4",), "PLANNED", (
             ("Schemes are announced in class but not published, and students miss them",
              "Each EEE course posts its assessment scheme on the LMS in week 1", "", ""),
         )),
    Item("Collect employer feedback through the stakeholder survey", "MEETING", "officer",
         None, "2026-11-15", ("10-2",), "IMPLEMENTED", (
             ("Employers were never asked; the survey only reached students and alumni",
              "Add an employer questionnaire and send it to 60 industry partners", "", ""),
         ), proof_existing="Stakeholder survey results 2025"),
    Item("EEE laboratory inventory is out of date", "AUDIT", "EEE", "EEE", "2026-11-30",
         ("8-4",), "PLANNED", (
             ("No one is responsible for updating the inventory after purchases",
              "The lab in-charge updates the inventory each semester; the focal person checks it",
              "", ""),
         ), details="Internal audit, October 2026: the inventory on file is from 2021."),
    Item("Students rate access to library e-resources low (2.9 of 5)", "SURVEY", "officer",
         None, "2027-02-28", ("8-2",), "IDENTIFIED",
         details="Stakeholder survey 2026, student questionnaire, item 14."),
    Item("Student grievance procedure not yet approved by the Syndicate", "EXTERNAL_REVIEW",
         "director", None, "2026-12-20", ("3-6",), "PLANNED", (
             ("The draft was never placed before the Syndicate",
              "Place the revised procedure on the Syndicate's December agenda", "", ""),
         )),
    Item("Orientation programme had no session on academic integrity", "AUDIT", "officer",
         None, "2026-09-30", ("6-4",), "CLOSED", (
             ("The programme was copied from earlier years without review",
              "Add a one-hour academic integrity session, run by the proctor's office", "",
              "Spring 2026 programme included the session; 410 students attended"),
         ), proof_existing="Orientation programme for new students, Spring 2026"),
    Item("Make-up classes recorded on paper in EEE", "AUDIT", "EEE", "EEE", "2026-12-31",
         ("5-3",), "DROPPED",
         reason="The student information system now records make-up classes; no separate "
                "action is needed."),
)

MEETING_ONE = {
    "title": "IQAC committee, 1st meeting 2026-2027",
    "held_on": "2026-08-20",
    "location": "Board room, administrative building",
    "agenda": "1. Confirmation of the minutes of the last meeting\n"
              "2. Annual work plan 2026-2027\n"
              "3. Course file audit findings\n"
              "4. Stakeholder survey 2026\n"
              "5. Any other business",
    "guests": "Two external members (industry), one student representative",
    "minutes": "1. The minutes of the last meeting were confirmed without change.\n"
               "2. The IQAC Officer presented the draft work plan for 2026-2027. The committee "
               "asked that every activity name an owner and a due date before approval.\n"
               "3. The internal audit found course files compiled only before accreditation "
               "visits. The committee resolved that files be checked every semester.\n"
               "4. The survey will add an employer questionnaire this year.\n"
               "5. EEE will publish assessment schemes to students in the first week.\n"
               "The meeting closed with thanks to the chair.",
}
MEETING_TWO = {
    "title": "IQAC committee, 2nd meeting 2026-2027",
    "held_on": "2026-12-17",
    "location": "Board room, administrative building",
    "agenda": "1. Confirmation of the minutes of the 1st meeting\n"
              "2. Progress of the work plan and overdue activities\n"
              "3. CQI register: items awaiting review\n"
              "4. Preparation of the AQAR 2025-2026",
}


async def _proof(db, org_id, owner, officer, title: str, criteria) -> UUID:
    """A synthetic proof document, uploaded by the item's owner and verified by the IQAC."""
    service = IqacService(db)
    body = text_pdf(title, ["Synthetic demo document, generated for the IQAC demo.", "",
                            "Evidence that a CQI action was carried out."])
    detail = await service.upload(
        _access(owner, org_id, review=False), filename=f"{title[:50].lower()}.pdf".replace(" ", "-"),
        content_type="application/pdf", body=body, title=title, document_type="RECORD",
        description="Synthetic demo document.", department_id=owner.department_id,
        academic_year=PLAN_YEAR, criterion_ids=[c.id for c in criteria],
    )
    await service.verify(_access(officer, org_id, review=True), detail.id, "Checked")
    return detail.id


async def _seed_register(db, org_id, departments, people, criteria) -> None:
    """Two committee meetings and a CQI register with items at every stage."""
    if await db.scalar(select(Meeting.id).where(Meeting.organization_id == org_id).limit(1)):
        print("  meetings already present; not adding the register again")
        return
    officer, director = people["officer"], people["director"]
    iqac = _access(officer, org_id, review=True)
    reviewer = _access(director, org_id, review=True)
    meetings = MeetingService(db)
    register = CqiRegisterService(db)
    members = [people[k].id for k in ("director", "officer", "CSE", "EEE")]

    first = await meetings.create(iqac, MeetingCreate(
        title=MEETING_ONE["title"], meeting_type="IQAC_COMMITTEE",
        held_on=date.fromisoformat(MEETING_ONE["held_on"]), location=MEETING_ONE["location"],
        agenda=MEETING_ONE["agenda"], attendee_user_ids=members, guests=MEETING_ONE["guests"],
    ))
    documents = {
        d.title: d.id
        for d in (await db.execute(select(EvidenceDocument).where(
            EvidenceDocument.organization_id == org_id))).scalars()
    }
    for item in ITEMS:
        owner = people[item.owner]
        dept = departments.get(item.dept) if item.dept else None
        linked = [criteria[c] for c in item.criteria]
        data = CqiItemCreate(
            title=item.title, description=item.details,
            source=item.source if item.source != "MEETING" else "OTHER",
            department_id=dept.id if dept else None, owner_user_id=owner.id,
            due_date=date.fromisoformat(item.due), criterion_ids=[c.id for c in linked],
        )
        if item.source == "MEETING":
            meeting = await db.get(Meeting, first.id)
            raised = await register.raise_item(iqac, data, meeting=meeting)
        else:
            raised = await register.raise_item(iqac, data)
        work = _access(owner, org_id, review=item.owner in ("director", "officer"))
        stage = item.stage
        if stage == "DROPPED":
            await register.drop(iqac, raised.id, item.reason or "No longer needed")
        for n, (cause, action, proof, review) in enumerate(item.cycles):
            await register.plan(work, raised.id, cause, action, None)
            if stage == "PLANNED":
                break
            if proof:
                doc_id = await _proof(db, org_id, owner, officer, proof, linked)
                ids = [doc_id]
            else:
                ids = [documents[item.proof_existing]]
            current = (await register.item_detail(work, raised.id)).evidence
            await register.set_evidence(work, raised.id, [d.id for d in current] + ids)
            await register.implemented(work, raised.id, None)
            if stage == "IMPLEMENTED":
                break
            last = n == len(item.cycles) - 1
            await register.review(reviewer, raised.id, last, review)
        print(f"  {stage:<11} CQI {item.title}")

    await meetings.update(iqac, first.id, MeetingUpdate(minutes=MEETING_ONE["minutes"]))
    await meetings.finalize(iqac, first.id, file_as_evidence=True,
                            criterion_ids=[criteria["10-1"].id])
    await meetings.create(iqac, MeetingCreate(
        title=MEETING_TWO["title"], meeting_type="IQAC_COMMITTEE",
        held_on=date.fromisoformat(MEETING_TWO["held_on"]), location=MEETING_TWO["location"],
        agenda=MEETING_TWO["agenda"], attendee_user_ids=members,
    ))
    print(f"  meetings: one held (minutes filed as evidence), one on {MEETING_TWO['held_on']}")


# ── Surveys ───────────────────────────────────────────────────────────────────

# Per template: (responses, mean rating per rating question in order, choice weights).
SURVEYS = (
    ("student", "Student satisfaction survey 2026-2027", "OPEN", 64,
     (4.1, 3.8, 3.6, 3.2, 3.9, 2.9, 3.4, 3.1, 3.7), (0.68, 0.12, 0.20)),
    ("employer", "Employer feedback survey 2026", "CLOSED", 18,
     (3.9, 3.6, 3.3, 4.0, 4.2, 3.9), (0.83, 0.06, 0.11)),
    ("alumni", "Alumni survey 2026-2027", "DRAFT", 0, (), ()),
)
COMMENTS = (
    "More e-books and journal access from home, please.",
    "Lab computers need updating.",
    "Feedback on assignments comes too late to help.",
    "Wi-Fi in the library is very slow.",
    "Advisors are helpful but hard to find in exam weeks.",
    "More industry visits and guest lectures.",
    "Graduates need more practice presenting their work.",
    "Good technical grounding; teamwork could be stronger.",
)


def _rating(rng, mean: float) -> int:
    """A 1-5 rating whose average over many draws is close to mean."""
    value = round(rng.gauss(mean, 0.9))
    return max(1, min(5, value))


async def _seed_surveys(db, org_id, people, criteria) -> None:
    import random

    if await db.scalar(select(Survey.id).where(Survey.organization_id == org_id).limit(1)):
        print("  surveys already present; not adding them again")
        return
    rng = random.Random(2026)
    officer = _access(people["officer"], org_id, review=True)
    service = SurveyService(db)
    for key, title, status, count, means, weights in SURVEYS:
        template = next(t for t in service.templates() if t.key == key)
        survey = await service.create(officer, SurveyCreate(
            title=title, audience=template.audience, academic_year=PLAN_YEAR,
            template=key, description=template.description,
        ))
        if status == "DRAFT":
            print(f"  survey     {title} (draft)")
            continue
        await service.open(officer, survey.id)
        ratings = iter(means)
        plan = []
        for q in survey.questions:
            if q.kind == "RATING":
                plan.append((q, next(ratings)))
            else:
                plan.append((q, None))
        for _ in range(count):
            answers = {}
            for q, mean in plan:
                if q.kind == "RATING":
                    answers[str(q.id)] = _rating(rng, mean)
                elif q.kind == "CHOICE":
                    w = list(weights) + [0.0] * (len(q.options) - len(weights))
                    answers[str(q.id)] = rng.choices(q.options, weights=w[:len(q.options)]
                                                     if any(w) else None)[0]
                elif rng.random() < 0.3:
                    answers[str(q.id)] = rng.choice(COMMENTS)
            db.add(SurveyResponse(organization_id=org_id, survey_id=survey.id,
                                  answers=answers, client_token=f"demo-{rng.getrandbits(64):x}"))
        await db.commit()
        if status == "CLOSED":
            await service.close(officer, survey.id)
            await service.file_results(officer, survey.id, [criteria["10-2"].id])
        print(f"  survey     {title}: {count} responses, {status.lower()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--org-id", required=True, type=UUID)
    parser.add_argument("--no-upload", action="store_true",
                        help="Don't store the files in Cloudinary (they can't be opened then)")
    args = parser.parse_args()
    asyncio.run(seed(args.org_id, upload=not args.no_upload))


if __name__ == "__main__":
    main()
