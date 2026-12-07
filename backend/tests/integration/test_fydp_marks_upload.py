"""Uploading FYDP marks per CO from a spreadsheet.

The FYDP itself runs on another platform; at the end the coordinator (whole course) or a
section teacher (own section) uploads each student's marks per CO. The file is checked
first and nothing is saved until it is confirmed; the same rules as typing marks apply.
"""
import io
import json
import uuid
from datetime import date

from httpx import AsyncClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import (
    MarksheetMark,
    MarksheetQuestion,
    ResultPublication,
    Student,
    StudentEnrollment,
)
from app.modules.audit.models import AuditLog
from app.modules.curriculum.models import (
    AcademicTerm,
    Batch,
    Course,
    Curriculum,
    FacultyAssignment,
    Section,
    SectionOffering,
)
from app.modules.fydp.models import FYDPCompiledQuestion
from app.modules.iam.models import User
from app.modules.obe.models import CourseOutcome
from app.modules.org.models import Department, Program
from app.modules.ref_data.models import CourseCategory
from tests.conftest import TEST_ORG_ID, TEST_TEACHER_EMAIL

BASE = "/api/v1/fydp-marks"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _fydp_course(db: AsyncSession, course_type: str = "THESIS_DEFENSE") -> dict:
    """An FYDP course with CO1–CO3 and two sections (A, B) of two students each."""
    sfx = uuid.uuid4().hex[:8]
    dept = Department(organization_id=TEST_ORG_ID, name=f"Up Dept {sfx}", short_name=f"U{sfx}")
    db.add(dept)
    await db.flush()
    program = Program(
        organization_id=TEST_ORG_ID, department_id=dept.id, title=f"Up Program {sfx}",
        acronym=f"UP{sfx}", program_type="UNDERGRADUATE", minimum_duration_semesters=12,
        total_credits=148, study_mode="FULL_TIME",
    )
    db.add(program)
    await db.flush()
    curriculum = Curriculum(
        organization_id=TEST_ORG_ID, program_id=program.id, name=f"Up Curriculum {sfx}",
        code=f"UC{sfx}", effective_year=2025,
    )
    category = CourseCategory(organization_id=TEST_ORG_ID, name=f"Up Project {sfx}")
    db.add_all([curriculum, category])
    await db.flush()
    course = Course(
        organization_id=TEST_ORG_ID, course_category_id=category.id, course_type=course_type,
        code=f"FYDP{sfx}", title="Final Year Design Project", credits=6,
    )
    batch = Batch(organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, name=f"B{sfx}")
    term = AcademicTerm(
        organization_id=TEST_ORG_ID, name=f"Term {sfx}", year=7000 + int(sfx[:4], 16) % 2000,
        season="FALL", start_date=date(2026, 9, 1), end_date=date(2026, 12, 20), status="ACTIVE",
    )
    db.add_all([course, batch, term])
    await db.flush()
    cos = {}
    for n in range(1, 4):
        co = CourseOutcome(
            organization_id=TEST_ORG_ID, curriculum_id=curriculum.id, course_id=course.id,
            code=f"CO{n}", statement=f"FYDP outcome {n}",
        )
        db.add(co)
        await db.flush()
        cos[co.code] = co.id
    offerings, enrollments, ids = {}, {}, {}
    for name in ("A", "B"):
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
        for i in range(2):
            student = Student(
                organization_id=TEST_ORG_ID, student_id_number=f"{sfx}-{name}{i}",
                full_name=f"Student {name}{i}", program_id=program.id, batch_id=batch.id,
            )
            db.add(student)
            await db.flush()
            enrollment = StudentEnrollment(
                organization_id=TEST_ORG_ID, student_id=student.id, section_offering_id=offering.id,
            )
            db.add(enrollment)
            await db.flush()
            enrollments[f"{name}{i}"] = enrollment.id
            ids[f"{name}{i}"] = student.student_id_number
    await db.commit()
    return {
        "course_id": course.id, "term_id": term.id, "offerings": offerings, "cos": cos,
        "enrollments": enrollments, "ids": ids, "sfx": sfx,
    }


def _xlsx(rows: list[list]) -> bytes:
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _course_params(c: dict) -> dict:
    return {"course_id": str(c["course_id"]), "academic_term_id": str(c["term_id"])}


async def _send(client, step, headers, data, params, filename="marks.xlsx"):
    return await client.post(
        f"{BASE}/{step}", headers=headers, params=params, files={"file": (filename, data, XLSX)},
    )


async def _set_up(client, headers, c, full=(("CO1", 10), ("CO2", 10), ("CO3", 20))):
    for oid in c["offerings"].values():
        resp = await client.put(
            f"/api/v1/marksheets/{oid}/questions", headers=headers, params={"exam_type": "FINAL"},
            json={"questions": [
                {"label": code, "max_marks": str(m), "course_outcome_id": str(c["cos"][code]),
                 "order_index": i}
                for i, (code, m) in enumerate(full)
            ]},
        )
        assert resp.status_code == 200, resp.text


async def _saved(db: AsyncSession, c: dict) -> dict[tuple[str, str], object]:
    """(student key, CO) -> saved mark ("A" for absent)."""
    by_enrollment = {v: k for k, v in c["enrollments"].items()}
    rows = (await db.execute(
        select(MarksheetMark, MarksheetQuestion.label)
        .join(MarksheetQuestion, MarksheetQuestion.id == MarksheetMark.question_id)
        .where(MarksheetMark.student_enrollment_id.in_(list(c["enrollments"].values())))
        .execution_options(populate_existing=True)
    )).all()
    return {
        (by_enrollment[m.student_enrollment_id], label): "A" if m.is_absent else float(m.marks_obtained)
        for m, label in rows
    }


async def test_coordinator_upload_sets_up_the_columns_and_saves_after_confirming(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    c = await _fydp_course(db_session)
    ids = c["ids"]
    data = _xlsx([
        ["SL", "Student ID", "Name", "CO1 (10)", "CO2 (10)", "CO3 (20)", "Total"],
        [1, ids["A0"], "x", 8, 7.5, 15, 30.5],
        [2, ids["A1"].lower(), "x", "A", "a", "Ab", 0],
        [3, ids["B0"], "x", 10, 10, 20, 40],
        [4, ids["B1"], "x", 5, None, 12, 17],
        [5, "999-99-9999", "Not enrolled", 1, 1, 1, 3],
    ])

    preview = await _send(client, "preview", auth_headers, data, _course_params(c))
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert p["errors"] == [] and p["can_import"] is True
    assert p["sets_up_columns"] is True
    assert [(col["code"], col["full_marks"]) for col in p["columns"]] == [
        ("CO1", "10"), ("CO2", "10"), ("CO3", "20"),
    ]
    assert (p["marks_to_save"], p["students_to_update"]) == (11, 4)
    assert [(s["enrolled"], s["in_file"], s["marks_to_save"], s["editable"]) for s in p["sections"]] == [
        (2, 2, 6, True), (2, 2, 5, True),
    ]
    assert [r["status"] for r in p["rows"]] == ["ok", "ok", "ok", "ok", "unknown"]
    assert p["rows"][1]["marks"] == {"CO1": "A", "CO2": "A", "CO3": "A"}
    assert any("999-99-9999" in w for w in p["warnings"])
    assert p["ignored_headers"] == ["SL", "Total"]
    # Checking a file saves nothing.
    assert await db_session.scalar(select(func.count(MarksheetQuestion.id)).where(
        MarksheetQuestion.section_offering_id.in_(list(c["offerings"].values()))
    )) == 0

    done = await _send(client, "import", auth_headers, data, _course_params(c))
    assert done.status_code == 200, done.text
    assert done.json()["marks_saved"] == 11 and done.json()["set_up_columns"] is True
    assert await _saved(db_session, c) == {
        ("A0", "CO1"): 8, ("A0", "CO2"): 7.5, ("A0", "CO3"): 15,
        ("A1", "CO1"): "A", ("A1", "CO2"): "A", ("A1", "CO3"): "A",
        ("B0", "CO1"): 10, ("B0", "CO2"): 10, ("B0", "CO3"): 20,
        ("B1", "CO1"): 5, ("B1", "CO3"): 12,
    }
    # The marksheet shows them like typed marks, with columns linked to the COs.
    grid = await client.get(
        f"/api/v1/marksheets/{c['offerings']['A']}/grid", headers=auth_headers,
        params={"exam_type": "FINAL"},
    )
    assert [(q["label"], q["max_marks"], q["course_outcome_id"]) for q in grid.json()["questions"]] == [
        (code, str(m), str(c["cos"][code])) for code, m in (("CO1", "10.00"), ("CO2", "10.00"), ("CO3", "20.00"))
    ]
    audits = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == "FYDP_MARKS_IMPORTED",
        AuditLog.entity_id.in_(list(c["offerings"].values())),
    ))).all()
    assert sorted(json.loads(a.extra)["marks_saved"] for a in audits) == [5, 6]

    # The same file again changes nothing.
    again = (await _send(client, "preview", auth_headers, data, _course_params(c))).json()
    assert (again["sets_up_columns"], again["marks_to_save"], again["can_import"]) == (False, 0, False)
    assert any(w.startswith("Nothing to save") for w in again["warnings"])
    refused = await _send(client, "import", auth_headers, data, _course_params(c))
    assert refused.status_code == 422


async def test_problems_in_the_file_block_the_whole_upload(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    c = await _fydp_course(db_session)
    await _set_up(client, auth_headers, c)
    ids = c["ids"]
    data = _xlsx([
        ["Student ID", "CO1 (10)", "CO2 (5)", "CO4"],
        [ids["A0"], 11, 4, None],        # over CO1's full marks
        [ids["A1"], "seven", 4, None],   # not a mark
        [ids["B0"], 6, 4, None],
        [ids["B0"], 7, 4, None],         # twice
        [ids["B1"], "A", 4, None],       # absent for one CO only
    ])
    p = (await _send(client, "preview", auth_headers, data, _course_params(c))).json()
    assert p["can_import"] is False
    errors = "\n".join(p["errors"])
    assert "CO4 is not a course outcome" in errors
    assert '"CO2 (5)" gives 5 full marks, but CO2 carries 10' in errors
    assert f"Row 2 ({ids['A0']}): CO1 is 11, more than its full marks (10)" in errors
    assert f'Row 3 ({ids["A1"]}): CO1 is "seven"' in errors
    assert f"{ids['B0']} is in the file twice (row 4 and row 5)" in errors
    assert f"Row 6 ({ids['B1']}) is absent (A) for CO1 but has marks for CO2" in errors
    assert any("no column for CO3" in w for w in p["warnings"])

    resp = await _send(client, "import", auth_headers, data, _course_params(c))
    assert resp.status_code == 422
    assert await _saved(db_session, c) == {}


async def test_blank_keeps_a_saved_mark_and_absence_covers_the_whole_fydp(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    c = await _fydp_course(db_session)
    await _set_up(client, auth_headers, c)
    ids = c["ids"]
    first = _xlsx([["ID", "CO1", "CO2", "CO3"], [ids["A0"], 6, 6, 12], [ids["A1"], 5, 5, 10]])
    assert (await _send(client, "import", auth_headers, first, _course_params(c))).status_code == 200

    # A later export without CO3: A0's CO1 left empty; A1 absent, so absent in every CO.
    second = _xlsx([["Roll No", "CO1", "CO2"], [ids["A0"], None, 7], [ids["A1"], "A", "Absent"]])
    p = (await _send(client, "preview", auth_headers, second, _course_params(c))).json()
    assert p["errors"] == [] and p["marks_to_save"] == 4
    assert any("no column for CO3" in w for w in p["warnings"])
    assert p["missing_students"] == [f"{ids['B0']} Student B0", f"{ids['B1']} Student B1"]
    assert (await _send(client, "import", auth_headers, second, _course_params(c))).status_code == 200
    assert await _saved(db_session, c) == {
        ("A0", "CO1"): 6, ("A0", "CO2"): 7, ("A0", "CO3"): 12,
        ("A1", "CO1"): "A", ("A1", "CO2"): "A", ("A1", "CO3"): "A",
    }

    # A1 turns out to have been marked after all: marks replace the absence, and the CO the
    # file has no mark for is no longer "absent" but empty, as in the marksheet.
    third = _xlsx([["ID", "CO1", "CO2"], [ids["A1"], 5, 6]])
    p = (await _send(client, "preview", auth_headers, third, _course_params(c))).json()
    assert p["errors"] == [] and p["marks_to_save"] == 3
    assert (await _send(client, "import", auth_headers, third, _course_params(c))).status_code == 200
    saved = await _saved(db_session, c)
    assert {k: v for k, v in saved.items() if k[0] == "A1"} == {("A1", "CO1"): 5, ("A1", "CO2"): 6}


async def test_section_teacher_uploads_only_for_their_own_section(
    client: AsyncClient, db_session: AsyncSession, auth_headers, teacher_auth_headers,
):
    c = await _fydp_course(db_session)
    ids = c["ids"]
    teacher_id = await db_session.scalar(select(User.id).where(User.email == TEST_TEACHER_EMAIL))
    db_session.add(FacultyAssignment(
        section_offering_id=c["offerings"]["A"], user_id=teacher_id, role_in_course="SECTION_TEACHER",
    ))
    await db_session.commit()
    data = _xlsx([
        ["Student ID", "CO1 (10)", "CO2 (10)", "CO3 (20)"],
        [ids["A0"], 9, 9, 18], [ids["B0"], 1, 1, 1],
    ])
    own = {"section_offering_id": str(c["offerings"]["A"])}

    # Before anything is set up the template has every CO of the course, without full marks.
    template = await client.get(f"{BASE}/template", headers=auth_headers, params=_course_params(c))
    header = [cell.value for cell in load_workbook(io.BytesIO(template.content))["FYDP marks"][1]]
    assert header == ["Student ID", "Student Name", "Section", "CO1", "CO2", "CO3"]

    # A teacher can't set up the FYDP columns.
    p = (await _send(client, "preview", teacher_auth_headers, data, own)).json()
    assert p["can_import"] is False and "not set up for this course yet" in p["errors"][0]

    # The coordinator fills the template's header for the COs this FYDP marks; unused ones stay.
    setup_file = _xlsx([
        ["Student ID", "Student Name", "Section", "CO1 (10)", "CO2 (10)", "CO3"],
        [ids["A1"], "x", "A", 4, 5, None],
    ])
    p = (await _send(client, "preview", auth_headers, setup_file, _course_params(c))).json()
    assert p["errors"] == [] and p["sets_up_columns"] is True
    assert [col["code"] for col in p["columns"]] == ["CO1", "CO2"]
    await _set_up(client, auth_headers, c)
    terms = await client.get(f"{BASE}/terms", headers=teacher_auth_headers,
                             params={"course_id": str(c["course_id"])})
    assert [(t["id"], t["sections"]) for t in terms.json()] == [(str(c["term_id"]), 1)]

    # The whole course's file: section B's rows are shown and skipped.
    p = (await _send(client, "preview", teacher_auth_headers, data, _course_params(c))).json()
    assert p["errors"] == [] and p["marks_to_save"] == 3
    assert [(r["student_id"], r["status"], r["note"]) for r in p["rows"]] == [
        (ids["A0"], "ok", None), (ids["B0"], "skipped", "You don't teach this section"),
    ]
    assert [s["editable"] for s in p["sections"]] == [True, False]
    done = await _send(client, "import", teacher_auth_headers, data, own)
    assert done.status_code == 200, done.text
    assert await _saved(db_session, c) == {("A0", "CO1"): 9, ("A0", "CO2"): 9, ("A0", "CO3"): 18}

    other = {"section_offering_id": str(c["offerings"]["B"])}
    p = (await _send(client, "preview", teacher_auth_headers, data, other)).json()
    assert p["can_import"] is False and p["marks_to_save"] == 0

    # The template lists only the teacher's students, with saved marks filled in.
    template = await client.get(f"{BASE}/template", headers=teacher_auth_headers, params=own)
    assert template.status_code == 200
    sheet = load_workbook(io.BytesIO(template.content))["FYDP marks"]
    assert [list(r) for r in sheet.iter_rows(values_only=True)] == [
        ["Student ID", "Student Name", "Section", "CO1 (10)", "CO2 (10)", "CO3 (20)"],
        [ids["A0"], "Student A0", f"A{c['sfx']}", 9, 9, 18],
        [ids["A1"], "Student A1", f"A{c['sfx']}", None, None, None],
    ]


async def test_locked_sections_are_skipped(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    c = await _fydp_course(db_session)
    await _set_up(client, auth_headers, c)
    db_session.add(ResultPublication(
        organization_id=TEST_ORG_ID, section_offering_id=c["offerings"]["B"], status="SUBMITTED",
    ))
    await db_session.commit()
    ids = c["ids"]
    data = _xlsx([["ID", "CO1", "CO2", "CO3"], [ids["A0"], 1, 2, 3], [ids["B0"], 4, 5, 6]])
    p = (await _send(client, "preview", auth_headers, data, _course_params(c))).json()
    assert p["marks_to_save"] == 3
    assert p["rows"][1]["status"] == "skipped" and "locked" in p["rows"][1]["note"]
    assert any("1 student is skipped" in w for w in p["warnings"])
    assert (await _send(client, "import", auth_headers, data, _course_params(c))).status_code == 200
    assert set(await _saved(db_session, c)) == {("A0", "CO1"), ("A0", "CO2"), ("A0", "CO3")}


async def test_sections_compiled_from_the_fydp_boards_are_skipped(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    c = await _fydp_course(db_session)
    await _set_up(client, auth_headers, c)
    ids = c["ids"]
    first = _xlsx([["ID", "CO1", "CO2", "CO3"], [ids["A0"], 1, 2, 3], [ids["B0"], 4, 5, 6]])
    assert (await _send(client, "import", auth_headers, first, _course_params(c))).status_code == 200
    # Section B's marksheet now holds marks compiled from the FYDP boards.
    for question_id in (await db_session.scalars(
        select(MarksheetQuestion.id).where(
            MarksheetQuestion.section_offering_id == c["offerings"]["B"]
        )
    )).all():
        db_session.add(FYDPCompiledQuestion(
            organization_id=TEST_ORG_ID, section_offering_id=c["offerings"]["B"],
            question_id=question_id,
        ))
    await db_session.commit()

    data = _xlsx([["ID", "CO1", "CO2", "CO3"], [ids["A0"], 7, 8, 9], [ids["B0"], 9, 9, 19]])
    p = (await _send(client, "preview", auth_headers, data, _course_params(c))).json()
    assert p["marks_to_save"] == 3
    assert p["rows"][1]["status"] == "skipped" and "FYDP boards" in p["rows"][1]["note"]
    assert (await _send(client, "import", auth_headers, data, _course_params(c))).status_code == 200
    saved = await _saved(db_session, c)
    assert [saved[("A0", co)] for co in ("CO1", "CO2", "CO3")] == [7, 8, 9]
    assert [saved[("B0", co)] for co in ("CO1", "CO2", "CO3")] == [4, 5, 6]

    # The template has no rows for section B.
    template = await client.get(f"{BASE}/template", headers=auth_headers, params=_course_params(c))
    sheet = load_workbook(io.BytesIO(template.content))["FYDP marks"]
    assert {row[2] for row in sheet.iter_rows(min_row=2, values_only=True)} == {f"A{c['sfx']}"}


async def test_only_fydp_courses_take_an_upload(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    c = await _fydp_course(db_session, course_type="THEORY")
    data = _xlsx([["ID", "CO1 (10)"], [c["ids"]["A0"], 5]])
    resp = await _send(client, "preview", auth_headers, data, _course_params(c))
    assert resp.status_code == 409
    resp = await client.get(f"{BASE}/terms", headers=auth_headers, params={"course_id": str(c["course_id"])})
    assert resp.status_code == 409


# ── CO marks set on the course; the FYDP Committee uploads ───────────────────

async def _login_as(client, db: AsyncSession, role_name: str) -> dict:
    from app.core.security import hash_password
    from app.modules.iam.models import PasswordCredential, Role, UserRoleAssignment

    role = (await db.execute(select(Role).where(
        Role.organization_id == TEST_ORG_ID, Role.name == role_name,
    ))).scalar_one()
    sfx = uuid.uuid4().hex[:8]
    email = f"fydp.{sfx}@staff.example.edu"
    user = User(organization_id=TEST_ORG_ID, email=email, full_name=f"{role_name} {sfx}",
                employee_id=f"F{sfx}", status="ACTIVE")
    db.add(user)
    await db.flush()
    db.add(PasswordCredential(user_id=user.id, hashed_password=hash_password("Staff@123"),
                              must_change_password=False))
    db.add(UserRoleAssignment(user_id=user.id, role_id=role.id, scope_type="GLOBAL"))
    await db.commit()
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "Staff@123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _set_course_marks(db: AsyncSession, c: dict, marks) -> None:
    course = await db.get(Course, c["course_id"])
    course.fydp_co_marks = [{"code": code, "max_marks": str(m)} for code, m in marks]
    await db.commit()


async def test_fydp_course_takes_co_marks_when_created(
    client: AsyncClient, db_session: AsyncSession, auth_headers,
):
    category = CourseCategory(organization_id=TEST_ORG_ID, name=f"Proj {uuid.uuid4().hex[:8]}")
    db_session.add(category)
    await db_session.commit()
    body = {
        "course_category_id": str(category.id), "course_type": "THESIS_DEFENSE",
        "code": f"F{uuid.uuid4().hex[:6]}", "title": "Final Year Design Project", "credits": 6,
        "fydp_co_marks": [{"code": f"co{n}", "max_marks": 5 + n % 3} for n in range(12, 0, -1)],
    }
    created = await client.post("/api/v1/courses", headers=auth_headers, json=body)
    assert created.status_code == 201, created.text
    course = created.json()
    assert [m["code"] for m in course["fydp_co_marks"]] == [f"CO{n}" for n in range(1, 13)]
    assert [float(m["max_marks"]) for m in course["fydp_co_marks"]][:3] == [6, 7, 5]

    # Only FYDP courses carry them.
    theory = await client.post("/api/v1/courses", headers=auth_headers, json={
        **body, "course_type": "THEORY", "code": f"T{uuid.uuid4().hex[:6]}",
    })
    assert theory.status_code == 422
    repeated = await client.post("/api/v1/courses", headers=auth_headers, json={
        **body, "fydp_co_marks": [{"code": "CO1", "max_marks": 5}, {"code": "co1", "max_marks": 4}],
    })
    assert repeated.status_code == 422

    url = f"/api/v1/courses/{course['id']}"
    changed = await client.patch(url, headers=auth_headers,
                                 json={"fydp_co_marks": [{"code": "CO1", "max_marks": 50}]})
    assert [(m["code"], float(m["max_marks"])) for m in changed.json()["fydp_co_marks"]] == [("CO1", 50)]
    # Other edits keep them; an empty list clears them; so does no longer being an FYDP course.
    kept = await client.patch(url, headers=auth_headers, json={"title": "FYDP"})
    assert kept.json()["fydp_co_marks"] is not None
    cleared = await client.patch(url, headers=auth_headers, json={"fydp_co_marks": []})
    assert cleared.json()["fydp_co_marks"] is None
    await client.patch(url, headers=auth_headers,
                       json={"fydp_co_marks": [{"code": "CO1", "max_marks": 50}]})
    retyped = await client.patch(url, headers=auth_headers, json={"course_type": "THEORY"})
    assert retyped.json()["fydp_co_marks"] is None


async def test_committee_member_uploads_using_the_course_co_marks(
    client: AsyncClient, db_session: AsyncSession,
):
    c = await _fydp_course(db_session)
    await _set_course_marks(db_session, c, (("CO1", 10), ("CO2", 10), ("CO3", 20)))
    committee = await _login_as(client, db_session, "FYDP Committee")
    ids = c["ids"]

    listed = await client.get(f"{BASE}/courses", headers=committee)
    assert listed.status_code == 200, listed.text
    mine = [x for x in listed.json() if x["id"] == str(c["course_id"])]
    assert [(m["code"], float(m["max_marks"])) for m in mine[0]["co_marks"]] == [
        ("CO1", 10), ("CO2", 10), ("CO3", 20),
    ]
    assert mine[0]["terms"] == 1

    # The template has every student of the course and the course's CO marks in the header.
    template = await client.get(f"{BASE}/template", headers=committee, params=_course_params(c))
    assert template.status_code == 200, template.text
    sheet = load_workbook(io.BytesIO(template.content))["FYDP marks"]
    rows = [list(r) for r in sheet.iter_rows(values_only=True)]
    assert rows[0] == ["Student ID", "Student Name", "Section", "CO1 (10)", "CO2 (10)", "CO3 (20)"]
    assert sorted(r[0] for r in rows[1:]) == sorted(ids.values())

    # Plain CO headers are enough: full marks come from the course.
    data = _xlsx([
        ["Student ID", "CO1", "CO2", "CO3"],
        [ids["A0"], 8, 7, 15], [ids["A1"], 9, 9, 19], [ids["B0"], 10, 10, 20], [ids["B1"], "A", "A", "A"],
    ])
    p = (await _send(client, "preview", committee, data, _course_params(c))).json()
    assert p["errors"] == [] and p["can_import"] is True and p["sets_up_columns"] is True
    assert [(col["code"], col["full_marks"]) for col in p["columns"]] == [
        ("CO1", "10"), ("CO2", "10"), ("CO3", "20"),
    ]
    done = await _send(client, "import", committee, data, _course_params(c))
    assert done.status_code == 200, done.text
    assert done.json()["marks_saved"] == 12
    saved = await _saved(db_session, c)
    assert [saved[("A0", co)] for co in ("CO1", "CO2", "CO3")] == [8, 7, 15]
    assert saved[("B1", "CO2")] == "A"

    # Marks over a CO's full marks, a header that disagrees, or a CO the course doesn't
    # carry: nothing is saved.
    bad = _xlsx([["ID", "CO1 (15)", "CO2", "CO4"], [ids["A0"], 9, 11, 1]])
    p = (await _send(client, "preview", committee, bad, _course_params(c))).json()
    errors = "\n".join(p["errors"])
    assert '"CO1 (15)" gives 15 full marks, but CO1 carries 10' in errors
    assert "CO2 is 11, more than its full marks (10)" in errors
    assert "CO4 is not a course outcome" in errors
    assert p["can_import"] is False


async def test_course_co_marks_let_a_section_teacher_upload_first(
    client: AsyncClient, db_session: AsyncSession, teacher_auth_headers,
):
    c = await _fydp_course(db_session)
    # The course carries CO1 and CO2 only; CO3 is an outcome it doesn't mark.
    await _set_course_marks(db_session, c, (("CO2", 5), ("CO1", 10)))
    teacher_id = await db_session.scalar(select(User.id).where(User.email == TEST_TEACHER_EMAIL))
    db_session.add(FacultyAssignment(
        section_offering_id=c["offerings"]["A"], user_id=teacher_id, role_in_course="SECTION_TEACHER",
    ))
    await db_session.commit()
    ids = c["ids"]
    own = {"section_offering_id": str(c["offerings"]["A"])}

    listed = (await client.get(f"{BASE}/courses", headers=teacher_auth_headers)).json()
    assert [x["id"] for x in listed if x["id"] == str(c["course_id"])] == [str(c["course_id"])]

    extra = _xlsx([["ID", "CO1", "CO2", "CO3"], [ids["A0"], 9, 4, 3]])
    p = (await _send(client, "preview", teacher_auth_headers, extra, own)).json()
    assert any("CO3 has no full marks in" in e for e in p["errors"])

    data = _xlsx([["ID", "CO1", "CO2"], [ids["A0"], 9, 4]])
    done = await _send(client, "import", teacher_auth_headers, data, own)
    assert done.status_code == 200, done.text
    assert await _saved(db_session, c) == {("A0", "CO1"): 9, ("A0", "CO2"): 4}
    # Section A got the course's columns, in CO order; section B is untouched.
    labels = (await db_session.execute(
        select(MarksheetQuestion.label, MarksheetQuestion.max_marks, MarksheetQuestion.section_offering_id)
        .where(MarksheetQuestion.section_offering_id.in_(list(c["offerings"].values())))
        .order_by(MarksheetQuestion.order_index)
    )).all()
    assert [(label, float(m), o) for label, m, o in labels] == [
        ("CO1", 10, c["offerings"]["A"]), ("CO2", 5, c["offerings"]["A"]),
    ]
