"""Faculties group departments; the IQAC reads each department against BAETE and BAC."""
import uuid
from datetime import date
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attainment.models import POAttainmentResult
from app.modules.curriculum.models import AcademicTerm, Section, SectionOffering
from app.modules.iqac import baete
from app.modules.iqac.models import EvidenceDocument, EvidenceLink
from app.modules.iqac.structure import StructureService
from app.modules.obe.models import ProgramOutcome
from app.modules.org.models import Program
from tests.conftest import TEST_ORG_ID
from tests.integration.test_cqi_gaps import _build_scenario
from tests.integration.test_iqac_cqi_register import _item
from tests.integration.test_iqac_evidence import _login_as

ORG = "/api/v1"
IQAC = "/api/v1/iqac"


def _sfx() -> str:
    return uuid.uuid4().hex[:6].upper()


async def _faculty(client: AsyncClient, headers: dict, name: str = "Faculty of Engineering") -> dict:
    resp = await client.post(f"{ORG}/faculties", headers=headers,
                             json={"name": f"{name} {_sfx()}", "short_name": f"F{_sfx()}"})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _department(client: AsyncClient, headers: dict, faculty_id: str | None) -> dict:
    sfx = _sfx()
    resp = await client.post(f"{ORG}/departments", headers=headers, json={
        "name": f"Department {sfx}", "short_name": f"D{sfx}", "faculty_id": faculty_id,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _program(db: AsyncSession, department_id: str, engineering: bool) -> Program:
    sfx = _sfx()
    program = Program(
        organization_id=TEST_ORG_ID, department_id=uuid.UUID(department_id),
        title=f"BSc Program {sfx}", acronym=f"P{sfx}", program_type="UNDERGRADUATE",
        minimum_duration_semesters=8, total_credits=160, study_mode="FULL_TIME",
        is_engineering=engineering,
    )
    db.add(program)
    await db.commit()
    return program


async def _installed(client: AsyncClient, headers: dict, code: str) -> dict:
    """The organization's BAC or BAETE framework, installed if no other test did yet."""
    listed = (await client.get(f"{IQAC}/frameworks", headers=headers)).json()
    found = next((f for f in listed if f["code"] == code), None)
    if found is None:
        resp = await client.post(f"{IQAC}/frameworks/{code.lower()}", headers=headers)
        assert resp.status_code == 201, resp.text
        found = resp.json()
    return (await client.get(f"{IQAC}/frameworks/{found['id']}", headers=headers)).json()


async def _verified_evidence(db: AsyncSession, department_id: str, criterion_id: str) -> None:
    doc = EvidenceDocument(
        organization_id=TEST_ORG_ID, department_id=uuid.UUID(department_id),
        title=f"Evidence {_sfx()}", document_type="REPORT", status="VERIFIED",
    )
    db.add(doc)
    await db.flush()
    db.add(EvidenceLink(organization_id=TEST_ORG_ID, document_id=doc.id,
                        criterion_id=uuid.UUID(criterion_id)))
    await db.commit()


# ── Managing faculties ────────────────────────────────────────────────────────

async def test_faculty_is_created_once_per_short_name(client: AsyncClient, auth_headers):
    faculty = await _faculty(client, auth_headers)
    assert faculty["department_count"] == 0
    again = await client.post(f"{ORG}/faculties", headers=auth_headers, json={
        "name": "Another name", "short_name": faculty["short_name"].lower(),
    })
    assert again.status_code == 409

    renamed = await client.patch(f"{ORG}/faculties/{faculty['id']}", headers=auth_headers,
                                 json={"name": "Faculty of Engineering and Technology"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Faculty of Engineering and Technology"
    listed = (await client.get(f"{ORG}/faculties", headers=auth_headers)).json()
    assert faculty["id"] in [f["id"] for f in listed]


async def test_department_joins_and_leaves_a_faculty(client: AsyncClient, auth_headers):
    faculty = await _faculty(client, auth_headers)
    dept = await _department(client, auth_headers, faculty["id"])
    assert dept["faculty_id"] == faculty["id"]
    listed = (await client.get(f"{ORG}/faculties", headers=auth_headers)).json()
    assert next(f for f in listed if f["id"] == faculty["id"])["department_count"] == 1

    # A faculty with departments can't be archived.
    blocked = await client.post(f"{ORG}/faculties/{faculty['id']}/archive", headers=auth_headers)
    assert blocked.status_code == 409

    # Renaming the department keeps its faculty; an explicit null takes it out.
    kept = await client.patch(f"{ORG}/departments/{dept['id']}", headers=auth_headers,
                              json={"name": "Renamed department"})
    assert kept.json()["faculty_id"] == faculty["id"]
    out = await client.patch(f"{ORG}/departments/{dept['id']}", headers=auth_headers,
                             json={"faculty_id": None})
    assert out.status_code == 200
    assert out.json()["faculty_id"] is None

    archived = await client.post(f"{ORG}/faculties/{faculty['id']}/archive", headers=auth_headers)
    assert archived.status_code == 200
    assert archived.json()["status"] == "ARCHIVED"
    # An archived faculty takes no departments.
    refused = await client.patch(f"{ORG}/departments/{dept['id']}", headers=auth_headers,
                                 json={"faculty_id": faculty["id"]})
    assert refused.status_code == 409


async def test_unknown_faculty_is_refused_for_a_department(client: AsyncClient, auth_headers):
    resp = await client.post(f"{ORG}/departments", headers=auth_headers, json={
        "name": "Nowhere", "short_name": f"N{_sfx()}", "faculty_id": str(uuid.uuid4()),
    })
    assert resp.status_code == 404


async def test_program_is_flagged_as_engineering(client: AsyncClient, auth_headers, db_session):
    dept = await _department(client, auth_headers, None)
    program = await _program(db_session, dept["id"], engineering=False)
    resp = await client.patch(f"{ORG}/programs/{program.id}", headers=auth_headers,
                              json={"is_engineering": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_engineering"] is True


# ── BAETE template ────────────────────────────────────────────────────────────

async def test_baete_template_installs_nine_criteria_once(client: AsyncClient, auth_headers):
    fw = await _installed(client, auth_headers, "BAETE")
    assert fw["standards"] == 9
    assert fw["criteria"] == baete.criteria_count() == 41
    assert fw["standard_list"][1]["title"] == "Program Outcomes and Assessment"
    assert [c["code"] for c in fw["standard_list"][2]["criteria"]] == [
        "3.1", "3.2", "3.3", "3.4", "3.5", "3.6", "3.7",
    ]
    again = await client.post(f"{IQAC}/frameworks/baete", headers=auth_headers)
    assert again.status_code == 409


# ── The IQAC's faculty and department pages ───────────────────────────────────

async def test_faculty_lists_departments_with_baete_only_for_engineering(
    client: AsyncClient, auth_headers, db_session: AsyncSession,
):
    await _installed(client, auth_headers, "BAC")
    baete_fw = await _installed(client, auth_headers, "BAETE")
    faculty = await _faculty(client, auth_headers)
    eng = await _department(client, auth_headers, faculty["id"])
    biz = await _department(client, auth_headers, faculty["id"])
    await _program(db_session, eng["id"], engineering=True)
    await _program(db_session, biz["id"], engineering=False)
    criterion = baete_fw["standard_list"][0]["criteria"][0]
    await _verified_evidence(db_session, eng["id"], criterion["id"])

    listed = (await client.get(f"{IQAC}/faculties", headers=auth_headers)).json()
    summary = next(f for f in listed if f["id"] == faculty["id"])
    assert summary["departments"] == 2
    assert summary["programs"] == 2
    assert summary["engineering_programs"] == 1
    assert summary["bac"]["criteria"] == 2 * 66
    # Only the engineering department counts toward BAETE.
    assert summary["baete"]["criteria"] == 41

    detail = await client.get(f"{IQAC}/faculties/{faculty['id']}", headers=auth_headers)
    assert detail.status_code == 200
    by_id = {d["id"]: d for d in detail.json()["department_list"]}
    assert by_id[biz["id"]]["baete"] is None
    eng_baete = by_id[eng["id"]]["baete"]
    assert eng_baete["criteria"] == 41
    assert eng_baete["met"] >= 1
    assert [p["engineering"] for p in by_id[eng["id"]]["programs"]] == [True]


async def test_department_accreditation_has_both_bodies(
    client: AsyncClient, auth_headers, db_session: AsyncSession,
):
    await _installed(client, auth_headers, "BAC")
    await _installed(client, auth_headers, "BAETE")
    faculty = await _faculty(client, auth_headers)
    eng = await _department(client, auth_headers, faculty["id"])
    await _program(db_session, eng["id"], engineering=True)
    biz = await _department(client, auth_headers, faculty["id"])

    resp = await client.get(f"{IQAC}/departments/{eng['id']}/accreditation", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["faculty"]["id"] == faculty["id"]
    assert body["bac"]["code"] == "BAC"
    assert body["baete"]["code"] == "BAETE"
    assert len(body["programs"]) == 1
    assert body["programs"][0]["term"] is None

    plain = (await client.get(f"{IQAC}/departments/{biz['id']}/accreditation",
                              headers=auth_headers)).json()
    assert plain["baete"] is None
    assert plain["programs"] == []


async def test_departments_without_a_faculty_are_listed_together(
    client: AsyncClient, auth_headers,
):
    loose = await _department(client, auth_headers, None)
    listed = (await client.get(f"{IQAC}/faculties", headers=auth_headers)).json()
    assert listed[-1]["id"] == "unassigned"
    detail = (await client.get(f"{IQAC}/faculties/unassigned", headers=auth_headers)).json()
    assert loose["id"] in [d["id"] for d in detail["department_list"]]
    page = (await client.get(f"{IQAC}/departments/{loose['id']}/accreditation",
                             headers=auth_headers)).json()
    assert page["faculty"]["id"] == "unassigned"


async def test_unknown_faculty_and_department_are_not_found(client: AsyncClient, auth_headers):
    assert (await client.get(f"{IQAC}/faculties/{uuid.uuid4()}", headers=auth_headers)).status_code == 404
    assert (await client.get(f"{IQAC}/faculties/not-a-uuid", headers=auth_headers)).status_code == 404
    missing = await client.get(f"{IQAC}/departments/{uuid.uuid4()}/accreditation", headers=auth_headers)
    assert missing.status_code == 404


async def test_external_reviewer_reads_the_faculty_pages(
    client: AsyncClient, auth_headers, db_session: AsyncSession,
):
    await _faculty(client, auth_headers)
    reviewer = await _login_as(client, db_session, "External Reviewer")
    assert (await client.get(f"{IQAC}/faculties", headers=reviewer)).status_code == 200
    # Managing faculties is not theirs.
    resp = await client.post(f"{ORG}/faculties", headers=reviewer,
                             json={"name": "Not allowed", "short_name": f"X{_sfx()}"})
    assert resp.status_code == 403


# ── PO attainment for BAETE ───────────────────────────────────────────────────

async def _term_result(db: AsyncSession, s: dict, start: date, pcts: list[str]) -> None:
    """One term, with one offering per given PO1 attainment."""
    full = int(uuid.uuid4().hex, 16)
    term = AcademicTerm(
        organization_id=s["org_id"], name=f"Term {start.year} {_sfx()}",
        year=5000 + (full % 900), season="SPRING", start_date=start,
        end_date=date(start.year, 6, 30),
    )
    db.add(term)
    await db.flush()
    for pct in pcts:
        section = Section(organization_id=s["org_id"], name=f"S{_sfx()}")
        db.add(section)
        await db.flush()
        offering = SectionOffering(
            organization_id=s["org_id"], curriculum_id=s["curriculum_id"],
            batch_id=s["batch_id"], course_id=s["course_id"], academic_term_id=term.id,
            section_id=section.id,
        )
        db.add(offering)
        await db.flush()
        db.add(POAttainmentResult(
            organization_id=s["org_id"], section_offering_id=offering.id,
            program_outcome_id=s["po_id"], attainment_pct=Decimal(pct),
            contributing_co_count=1, students_above_threshold=5, total_students=10,
            is_attained=Decimal(pct) > 50,
        ))
    await db.flush()


async def test_po_attainment_reads_the_latest_term_mean(db_session: AsyncSession):
    s = await _build_scenario(db_session)
    db_session.add(ProgramOutcome(
        organization_id=s["org_id"], program_id=s["program_id"], code="PO2",
        statement="Identify, formulate and analyse complex engineering problems.",
        po_type="Problem analysis", order_index=2,
    ))
    await db_session.flush()
    await _term_result(db_session, s, date(2030, 1, 1), ["20.00"])
    await _term_result(db_session, s, date(2031, 1, 1), ["40.00", "70.00"])

    program = await db_session.get(Program, s["program_id"])
    result = await StructureService(db_session).program_outcomes(program)

    assert result.term.startswith("Term 2031")
    po1, po2 = result.outcomes
    assert po1.code == "PO1"
    assert po1.attainment_pct == 55.0  # mean of the latest term's sections
    assert po1.target_pct == 50.0
    assert po1.title == "Engineering knowledge."  # no short title: the statement
    assert po2.title == "Problem analysis"
    assert po2.attainment_pct is None  # not measured that term


async def test_iqac_departments_carry_their_faculty(client: AsyncClient, auth_headers):
    faculty = await _faculty(client, auth_headers)
    dept = await _department(client, auth_headers, faculty["id"])
    loose = await _department(client, auth_headers, None)
    listed = (await client.get(f"{IQAC}/departments", headers=auth_headers)).json()
    by_id = {d["id"]: d for d in listed}
    assert by_id[dept["id"]]["faculty_id"] == faculty["id"]
    assert by_id[dept["id"]]["faculty_short_name"] == faculty["short_name"]
    assert by_id[loose["id"]]["faculty_id"] is None
    # Departments without a faculty come last.
    assert listed.index(by_id[loose["id"]]) > listed.index(by_id[dept["id"]])


async def test_counts_can_cover_one_department(client: AsyncClient, auth_headers):
    """A department's page shows its own evidence and register counts."""
    faculty = await _faculty(client, auth_headers)
    dept = await _department(client, auth_headers, faculty["id"])
    other = await _department(client, auth_headers, faculty["id"])
    await _item(client, auth_headers, department_id=dept["id"])
    await _item(client, auth_headers, department_id=dept["id"])
    await _item(client, auth_headers, department_id=other["id"])

    everyone = (await client.get(f"{IQAC}/cqi/counts", headers=auth_headers)).json()
    own = (await client.get(f"{IQAC}/cqi/counts", headers=auth_headers,
                            params={"department_id": dept["id"]})).json()
    assert own["total"] == 2 and own["identified"] == 2
    assert everyone["total"] >= 3

    no_docs = (await client.get(f"{IQAC}/evidence/counts", headers=auth_headers,
                                params={"department_id": dept["id"]})).json()
    assert no_docs["total"] == 0
