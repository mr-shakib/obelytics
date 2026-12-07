"""
Import one semester of DIU OBE marks files into an organization.

Run (backend dir, venv active):
    python -m scripts.import_fall25 <bundle.json> --org DIU --credentials <out.md> [--dry-run]

The bundle is built from the semester's "CO & PO Attainment Assessment" workbooks
(see private/fall25_import/). It holds real student records, so it lives outside the
repository; this script only reads it.

What it writes, in one transaction:
  - the academic term (COMPLETED), batches, sections;
  - one user per section teacher: ACTIVE with a one-time password (must change it on
    first login) when the faculty list gave an email, otherwise INACTIVE with no login;
  - course outcomes and the CO-PO mapping each course's question matrix implies;
  - section offerings, teacher assignments, students, enrollments;
  - the Mid/Final question matrix and every mark (marksheet), plus one locked
    assessment per (exam, CO) so the attainment engine reproduces DIU's per-CO figure;
  - a published result per section.
Then it runs the attainment engine for every imported section.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import secrets
import string
import sys
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.security import hash_password
from app.modules.assessment.models import (
    Assessment,
    AssessmentCOWeight,
    MarksheetMark,
    MarksheetQuestion,
    ResultPublication,
    Student,
    StudentEnrollment,
    StudentMark,
)
from app.modules.attainment.engine import AttainmentEngine
from app.modules.audit.writer import write_audit_log
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Curriculum,
    FacultyAssignment,
    Section,
    SectionOffering,
)
from app.modules.iam.models import PasswordCredential, Role, User, UserRoleAssignment
from app.modules.obe.models import COPOMappingEntry, COPOMappingSet, CourseOutcome, ProgramOutcome
from app.modules.org.models import Department, Organization, Program
from app.modules.ref_data.models import AssessmentType

EXAM_NAME = {"MID": "Mid-term Exam", "FINAL": "Final Exam"}
OTHER_TYPE = {"project": "Project", "lab report": "Lab Report", "lab final": "Lab Final"}
TWO = Decimal("0.01")
TITLES = {"dr", "mr", "ms", "mrs", "prof", "engr", "eng"}


def dec(x: float) -> Decimal:
    return Decimal(str(x)).quantize(TWO, rounding=ROUND_HALF_UP)


def one_time_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(14))
        if (
            any(c.isdigit() for c in pw)
            and any(c.isupper() for c in pw)
            and any(c.islower() for c in pw)
        ):
            return pw


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", ".", text.lower()).strip(".")[:60]


def section_name(batch: str, letter: str) -> str:
    return f"Retake {letter}" if batch == "RE" else f"{batch}_{letter}"


def batch_name(batch: str) -> str:
    return "Retake (Fall 2025)" if batch == "RE" else f"Batch {batch}"


async def run(args) -> None:
    bundle = json.load(open(args.bundle))
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    creds: list[tuple[str, str, str]] = []

    async with sm() as s:
        org = (
            await s.execute(select(Organization).where(Organization.short_name == args.org))
        ).scalar_one()
        org_id = org.id
        admin_id = (
            (
                await s.execute(
                    select(User.id)
                    .join(UserRoleAssignment, UserRoleAssignment.user_id == User.id)
                    .join(Role, Role.id == UserRoleAssignment.role_id)
                    .where(User.organization_id == org_id, Role.name == "Super Admin")
                )
            )
            .scalars()
            .first()
        )
        dept_id = (
            (await s.execute(select(Department.id).where(Department.organization_id == org_id)))
            .scalars()
            .first()
        )
        teacher_role = (
            await s.execute(
                select(Role).where(Role.organization_id == org_id, Role.name == "Section Teacher")
            )
        ).scalar_one()
        types = {
            t.name: t.id
            for t in (
                await s.execute(
                    select(AssessmentType).where(AssessmentType.organization_id == org_id)
                )
            ).scalars()
        }
        curricula = {
            c.name: c
            for c in (
                await s.execute(select(Curriculum).where(Curriculum.organization_id == org_id))
            ).scalars()
        }
        programs = {
            p.id: p
            for p in (
                await s.execute(select(Program).where(Program.organization_id == org_id))
            ).scalars()
        }
        pos = defaultdict(dict)
        for po in (
            await s.execute(select(ProgramOutcome).where(ProgramOutcome.organization_id == org_id))
        ).scalars():
            if po.program_id:
                pos[po.program_id][po.code.upper()] = po.id

        # ── term ──────────────────────────────────────────────────────────────
        t = bundle["term"]
        term = (
            await s.execute(
                select(AcademicTerm).where(
                    AcademicTerm.organization_id == org_id,
                    AcademicTerm.year == t["year"],
                    AcademicTerm.season == t["season"],
                )
            )
        ).scalar_one_or_none()
        if term is not None:
            existing = (
                await s.execute(
                    select(SectionOffering.id).where(SectionOffering.academic_term_id == term.id)
                )
            ).first()
            if existing:
                raise SystemExit(
                    f"{t['name']} already has section offerings; refusing to import twice."
                )
        else:
            term = AcademicTerm(
                id=uuid.uuid4(),
                organization_id=org_id,
                name=t["name"],
                year=t["year"],
                season=t["season"],
                start_date=date.fromisoformat(t["start_date"]),
                end_date=date.fromisoformat(t["end_date"]),
                status="COMPLETED",
            )
            s.add(term)
            await s.flush()

        # ── batches and sections ──────────────────────────────────────────────
        batches: dict[tuple[str, str], uuid.UUID] = {}

        async def batch_id(curriculum_name: str, b: str) -> uuid.UUID:
            key = (curriculum_name, b)
            if key not in batches:
                cur = curricula[curriculum_name]
                name = batch_name(b)
                row = (
                    await s.execute(
                        select(Batch).where(Batch.curriculum_id == cur.id, Batch.name == name)
                    )
                ).scalar_one_or_none()
                if row is None:
                    prog = programs[cur.program_id]
                    sem = prog.minimum_duration_semesters
                    row = Batch(
                        id=uuid.uuid4(),
                        organization_id=org_id,
                        curriculum_id=cur.id,
                        name=name,
                        term_system="SEMESTER" if sem <= 8 else "TRIMESTER",
                        num_semesters=sem,
                        status="ACTIVE",
                    )
                    s.add(row)
                    await s.flush()
                batches[key] = row.id
            return batches[key]

        sections: dict[str, uuid.UUID] = {
            x.name: x.id
            for x in (
                await s.execute(select(Section).where(Section.organization_id == org_id))
            ).scalars()
        }
        new_sections = []
        for sec in bundle["sections"] + bundle["empty_sections"]:
            name = section_name(sec["batch"], sec["letter"])
            if name not in sections:
                sections[name] = uuid.uuid4()
                new_sections.append({"id": sections[name], "organization_id": org_id, "name": name})
        if new_sections:
            await s.execute(insert(Section), new_sections)

        # ── teachers ──────────────────────────────────────────────────────────
        users: dict[str, uuid.UUID] = {}
        existing_users = {u.email: u.id for u in (await s.execute(select(User))).scalars()}
        used_folders = {
            x["teacher"] for x in bundle["sections"] + bundle["empty_sections"] if x.get("teacher")
        }
        for tch in bundle["teachers"]:
            if tch["folder_name"] not in used_folders:
                continue
            email = tch["email"] or f"{slug(tch['folder_name'])}@no-login.diu.invalid"
            if email in existing_users:
                users[tch["folder_name"]] = existing_users[email]
                continue
            uid = uuid.uuid4()
            parts = tch["full_name"].replace(".", ". ").split()
            title = (
                parts.pop(0).rstrip(".") + "."
                if parts and parts[0].rstrip(".").lower() in TITLES
                else None
            )
            s.add(
                User(
                    id=uid,
                    organization_id=org_id,
                    email=email,
                    full_name=tch["full_name"],
                    title=title,
                    first_name=parts[0] if parts else None,
                    last_name=parts[-1] if parts else None,
                    employee_id=tch["employee_id"] or f"UNLISTED-{slug(tch['folder_name'])[:40]}",
                    faculty_type="FULL_TIME",
                    department_id=dept_id if tch["email"] else None,
                    designation=tch["designation"],
                    status="ACTIVE" if tch["email"] else "INACTIVE",
                )
            )
            await s.flush()
            if tch["email"]:
                pw = one_time_password()
                s.add(
                    PasswordCredential(
                        user_id=uid, hashed_password=hash_password(pw), must_change_password=True
                    )
                )
                creds.append((tch["full_name"], email, pw))
            s.add(
                UserRoleAssignment(
                    user_id=uid,
                    role_id=teacher_role.id,
                    scope_type="GLOBAL",
                    scope_id=None,
                    assigned_by=admin_id,
                )
            )
            existing_users[email] = uid
            users[tch["folder_name"]] = uid
        await s.flush()

        # ── course outcomes and CO-PO mapping ─────────────────────────────────
        co_ids: dict[tuple[str, str, str], uuid.UUID] = {}
        for c in bundle["courses"]:
            cur = curricula[c["curriculum"]]
            course_id = uuid.UUID(c["course_id"])
            for co in c["cos"]:
                existing = (
                    await s.execute(
                        select(CourseOutcome.id).where(
                            CourseOutcome.curriculum_id == cur.id,
                            CourseOutcome.course_id == course_id,
                            CourseOutcome.code == co["code"],
                        )
                    )
                ).scalar_one_or_none()
                if existing is None:
                    existing = uuid.uuid4()
                    s.add(
                        CourseOutcome(
                            id=existing,
                            organization_id=org_id,
                            curriculum_id=cur.id,
                            course_id=course_id,
                            code=co["code"],
                            statement=co["statement"],
                            created_by_user_id=admin_id,
                        )
                    )
                co_ids[(c["curriculum"], c["course_id"], co["code"])] = existing
            await s.flush()
            if c["mapping"]:
                ms = (
                    await s.execute(
                        select(COPOMappingSet).where(
                            COPOMappingSet.curriculum_id == cur.id,
                            COPOMappingSet.course_id == course_id,
                        )
                    )
                ).scalar_one_or_none()
                if ms is None:
                    ms = COPOMappingSet(
                        id=uuid.uuid4(),
                        organization_id=org_id,
                        curriculum_id=cur.id,
                        course_id=course_id,
                        created_by_user_id=admin_id,
                    )
                    s.add(ms)
                    await s.flush()
                for m in c["mapping"]:
                    po_id = pos[cur.program_id].get(m["po"].upper())
                    if po_id is None:
                        continue
                    s.add(
                        COPOMappingEntry(
                            mapping_set_id=ms.id,
                            course_outcome_id=co_ids[(c["curriculum"], c["course_id"], m["co"])],
                            program_outcome_id=po_id,
                            weight=m["weight"],
                            justification=m["justification"],
                        )
                    )
        await s.flush()

        # ── students ──────────────────────────────────────────────────────────
        student_ids: dict[str, uuid.UUID] = {
            x.student_id_number: x.id
            for x in (
                await s.execute(
                    select(Student).where(
                        Student.organization_id == org_id, Student.status != "WITHDRAWN"
                    )
                )
            ).scalars()
        }
        rows = []
        for sid, info in bundle["students"].items():
            if sid in student_ids:
                continue
            cur = curricula[info["curriculum"]]
            student_ids[sid] = uuid.uuid4()
            rows.append(
                {
                    "id": student_ids[sid],
                    "organization_id": org_id,
                    "student_id_number": sid,
                    "full_name": info["name"] or f"Student {sid}",
                    "email": None,
                    "program_id": cur.program_id,
                    # students seen only in retake sections belong to the term's retake batch
                    "batch_id": await batch_id(info["curriculum"], info["batch"] or "RE"),
                    "status": "ACTIVE",
                }
            )
        for i in range(0, len(rows), 2000):
            await s.execute(insert(Student), rows[i : i + 2000])

        # ── offerings, marks, assessments, results ────────────────────────────
        offering_ids: list[uuid.UUID] = []
        bulk = defaultdict(list)
        for sec in bundle["empty_sections"] + bundle["sections"]:
            cur = curricula[sec["curriculum"]]
            oid = uuid.uuid4()
            if "students" in sec:
                offering_ids.append(oid)
            bulk[SectionOffering].append(
                {
                    "id": oid,
                    "organization_id": org_id,
                    "curriculum_id": cur.id,
                    "batch_id": await batch_id(sec["curriculum"], sec["batch"]),
                    "course_id": uuid.UUID(sec["course_id"]),
                    "academic_term_id": term.id,
                    "section_id": sections[section_name(sec["batch"], sec["letter"])],
                    "status": "COMPLETED",
                }
            )
            teacher_id = users.get(sec.get("teacher"))
            if teacher_id:
                bulk[FacultyAssignment].append(
                    {
                        "id": uuid.uuid4(),
                        "section_offering_id": oid,
                        "user_id": teacher_id,
                        "role_in_course": "SECTION_TEACHER",
                    }
                )
            if "students" not in sec:
                continue

            enr = {}
            for st in sec["students"]:
                enr[st["id"]] = uuid.uuid4()
                bulk[StudentEnrollment].append(
                    {
                        "id": enr[st["id"]],
                        "organization_id": org_id,
                        "student_id": student_ids[st["id"]],
                        "section_offering_id": oid,
                        "status": "ACTIVE",
                    }
                )
            qs = sec["questions"]
            co_of = [co_ids[(sec["curriculum"], sec["course_id"], q["co"])] for q in qs]

            # marksheet: Mid and Final questions with every mark
            order = defaultdict(int)
            for k, q in enumerate(qs):
                if q["exam"] not in ("MID", "FINAL"):
                    continue
                order[q["exam"]] += 1
                qid = uuid.uuid4()
                bulk[MarksheetQuestion].append(
                    {
                        "id": qid,
                        "organization_id": org_id,
                        "section_offering_id": oid,
                        "exam_type": q["exam"],
                        "label": q["label"][:50],
                        "max_marks": dec(q["max"]),
                        "course_outcome_id": co_of[k],
                        "order_index": order[q["exam"]],
                    }
                )
                for st in sec["students"]:
                    m = st["marks"][k]
                    bulk[MarksheetMark].append(
                        {
                            "id": uuid.uuid4(),
                            "organization_id": org_id,
                            "question_id": qid,
                            "student_enrollment_id": enr[st["id"]],
                            "marks_obtained": None if m is None else dec(m),
                            "is_absent": m is None,
                            "entered_by_user_id": teacher_id,
                        }
                    )

            # one locked assessment per CO, holding every question set against it (Mid and Final
            # together), weight 100%: the engine's CO score is then exactly marks obtained / max
            # on that CO, the figure DIU's own sheet computes
            groups = defaultdict(list)
            for k, q in enumerate(qs):
                groups[q["co"]].append(k)
            for co, ks in sorted(groups.items(), key=lambda x: int(x[0][2:])):
                total = sum(qs[k]["max"] for k in ks)
                share = defaultdict(float)
                for k in ks:
                    share[qs[k]["exam"]] += qs[k]["max"]
                labels, main = [], max(share, key=share.get)
                for exam in share:
                    labels.append(EXAM_NAME.get(exam) or exam.split(":", 1)[1] or "Assessment")
                if main in EXAM_NAME:
                    type_name = EXAM_NAME[main]
                else:
                    type_name = next(
                        (v for key, v in OTHER_TYPE.items() if key in main.lower()), "Project"
                    )
                aid = uuid.uuid4()
                bulk[Assessment].append(
                    {
                        "id": aid,
                        "organization_id": org_id,
                        "section_offering_id": oid,
                        "assessment_type_id": types[type_name],
                        "name": f"{' + '.join(labels)} · {co}"[:255],
                        "total_marks": dec(total),
                        "weightage_percent": Decimal("100.00"),
                        "status": "LOCKED",
                    }
                )
                bulk[AssessmentCOWeight].append(
                    {
                        "id": uuid.uuid4(),
                        "assessment_id": aid,
                        "course_outcome_id": co_of[ks[0]],
                        "contribution_percent": Decimal("100.00"),
                    }
                )
                for st in sec["students"]:
                    vals = [st["marks"][k] for k in ks]
                    absent = all(v is None for v in vals)
                    bulk[StudentMark].append(
                        {
                            "id": uuid.uuid4(),
                            "organization_id": org_id,
                            "assessment_id": aid,
                            "student_enrollment_id": enr[st["id"]],
                            "marks_obtained": None if absent else dec(sum(v or 0 for v in vals)),
                            "is_absent": absent,
                            "entered_by_user_id": teacher_id,
                        }
                    )
            bulk[ResultPublication].append(
                {
                    "id": uuid.uuid4(),
                    "organization_id": org_id,
                    "section_offering_id": oid,
                    "status": "PUBLISHED",
                    "submitted_by_user_id": teacher_id,
                    "submitted_at": now,
                    "published_by_user_id": admin_id,
                    "published_at": now,
                }
            )

        for model in (
            SectionOffering,
            FacultyAssignment,
            StudentEnrollment,
            MarksheetQuestion,
            MarksheetMark,
            Assessment,
            AssessmentCOWeight,
            StudentMark,
            ResultPublication,
        ):
            rows = bulk[model]
            for i in range(0, len(rows), 5000):
                await s.execute(insert(model), rows[i : i + 5000])
            print(f"  {model.__tablename__:24s} {len(rows):7d}")

        write_audit_log(
            s,
            entity_type="academic_term",
            entity_id=term.id,
            action="SEMESTER_IMPORTED",
            org_id=org_id,
            actor_user_id=admin_id,
            extra={
                "source": "Fall 2025 OBE files (CO & PO attainment workbooks)",
                "offerings": len(bulk[SectionOffering]),
                "with_marks": len(offering_ids),
                "students": len(bundle["students"]),
                "teachers": len(users),
            },
        )
        if args.dry_run:
            await s.rollback()
            print("dry run: rolled back")
            await engine.dispose()
            return
        await s.commit()

        # ── attainment, through the app's own engine ──────────────────────────
        eng = AttainmentEngine(s)
        for i, oid in enumerate(offering_ids, 1):
            await eng.compute_for_section_offering(oid, org_id)
            if i % 100 == 0:
                await s.commit()
                print(f"  attainment computed for {i} sections")
        await s.commit()
        print(f"  attainment computed for {len(offering_ids)} sections")

    await engine.dispose()
    if args.credentials and creds:
        with open(args.credentials, "w") as f:
            f.write(
                "# Fall 2025 teacher accounts — one-time passwords\n\n"
                "Each teacher must change the password at first login. Send each one privately.\n\n"
                "| Name | Email | One-time password |\n|---|---|---|\n"
            )
            for name, email, pw in sorted(creds):
                f.write(f"| {name} | {email} | `{pw}` |\n")
        print(f"wrote {len(creds)} one-time passwords to {args.credentials}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("--org", default="DIU")
    ap.add_argument("--credentials")
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(run(ap.parse_args()))
