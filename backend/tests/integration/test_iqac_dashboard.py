"""IQAC step 4: dashboard, quality score, annual report, automatic effectiveness checks."""
import uuid
from datetime import date
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attainment.models import POAttainmentResult
from app.modules.cqi.detector import CQIGapDetector
from app.modules.cqi.models import POAttainmentGap
from app.modules.curriculum.models import AcademicTerm, SectionOffering
from app.modules.iqac.dashboard import combine
from app.modules.iqac.effectiveness import check_program, verdict
from app.modules.iqac.models import CqiItem
from app.modules.iqac.schemas import ScoreComponent
from tests.integration.test_cqi_gaps import _build_scenario
from tests.integration.test_iqac_evidence import (  # noqa: F401  (stored is a fixture)
    _department,
    stored,
)
from tests.integration.test_iqac_work_plan import _staff

BASE = "/api/v1/iqac"


def test_score_leaves_out_what_cannot_be_measured():
    parts = [
        ScoreComponent(key="a", label="A", value=80, weight=30, detail=""),
        ScoreComponent(key="b", label="B", value=None, weight=50, detail=""),
        ScoreComponent(key="c", label="C", value=40, weight=10, detail=""),
    ]
    assert combine(parts) == 70.0  # (80*30 + 40*10) / 40
    assert combine([parts[1]]) is None


def test_verdict_compares_with_the_gap_and_the_target():
    assert verdict(Decimal("41.5"), Decimal("58"), Decimal("50")) == "MET"
    assert verdict(Decimal("41.5"), Decimal("47"), Decimal("50")) == "IMPROVED"
    assert verdict(Decimal("41.5"), Decimal("41.5"), Decimal("50")) == "NOT_IMPROVED"


async def _later_term_result(db: AsyncSession, s: dict, pct: str) -> uuid.UUID:
    full = int(uuid.uuid4().hex, 16)
    term = AcademicTerm(
        organization_id=s["org_id"], name=f"Later {uuid.uuid4().hex[:6]}",
        year=6000 + (full % 900), season="SPRING",
        start_date=date(2027, 1, 1), end_date=date(2027, 6, 30),
    )
    db.add(term)
    await db.flush()
    offering = SectionOffering(
        organization_id=s["org_id"], curriculum_id=s["curriculum_id"], batch_id=s["batch_id"],
        course_id=s["course_id"], academic_term_id=term.id, section_id=s["section_id"],
    )
    db.add(offering)
    await db.flush()
    db.add(POAttainmentResult(
        organization_id=s["org_id"], section_offering_id=offering.id,
        program_outcome_id=s["po_id"], attainment_pct=Decimal(pct), contributing_co_count=1,
        students_above_threshold=7, total_students=10, is_attained=True,
    ))
    await db.flush()
    return offering.id


async def test_item_about_a_po_gap_is_checked_against_the_next_term(db_session: AsyncSession):
    s = await _build_scenario(db_session)
    gap = POAttainmentGap(
        organization_id=s["org_id"], program_id=s["program_id"], academic_term_id=s["term_id"],
        program_outcome_id=s["po_id"], aggregate_attainment_pct=Decimal("41.50"),
        threshold_pct=Decimal("50.00"), contributing_offering_count=1,
        attained_offering_count=0, status="ADDRESSED",
    )
    db_session.add(gap)
    await db_session.flush()
    item = CqiItem(organization_id=s["org_id"], number=1, title="PO1 below target",
                   source="ATTAINMENT_GAP", po_gap_id=gap.id, status="IMPLEMENTED")
    db_session.add(item)
    await db_session.flush()

    # No later results yet: nothing to say.
    assert await check_program(db_session, s["org_id"], s["program_id"]) == 0
    assert item.check_verdict is None

    # Publishing the next term's results runs the check through the gap detector.
    offering_id = await _later_term_result(db_session, s, "47.00")
    await CQIGapDetector(db_session).sync_for_section_offering(offering_id, s["org_id"])
    await db_session.flush()
    assert item.check_verdict == "IMPROVED"
    assert item.check_attainment_pct == Decimal("47.00")
    assert item.check_target_pct == Decimal("50.00")

    # Unchanged figures are not re-logged.
    assert await check_program(db_session, s["org_id"], s["program_id"]) == 0


async def test_dashboard_shows_the_score_and_what_needs_attention(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict
):
    resp = await client.get(f"{BASE}/dashboard", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [c["key"] for c in body["score"]["components"]] == [
        "evidence", "plan", "cqi", "attainment", "feedback"]
    assert sum(c["weight"] for c in body["score"]["components"]) == 100
    assert body["academic_year"][:4].isdigit()
    assert all(a["href"].startswith("/iqac") for a in body["attention"])

    dept = await _department(db_session)
    focal, _ = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    assert (await client.get(f"{BASE}/dashboard", headers=focal)).status_code == 200


async def test_annual_report_is_a_pdf_the_iqac_can_file(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict  # noqa: F811
):
    resp = await client.get(f"{BASE}/reports/annual", headers=auth_headers,
                            params={"academic_year": "2026-2027"})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF")
    assert b"Annual Quality Assurance Report 2026-2027" in resp.content

    dept = await _department(db_session)
    focal, _ = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    assert (await client.get(f"{BASE}/reports/annual", headers=focal)).status_code == 403
    assert (await client.post(f"{BASE}/reports/annual/file", headers=focal,
                              json={"academic_year": "2026-2027"})).status_code == 403

    officer, _ = await _staff(client, db_session, "IQAC Officer")
    filed = await client.post(f"{BASE}/reports/annual/file", headers=officer,
                              json={"academic_year": "2031-2032"})
    assert filed.status_code == 201, filed.text
    assert filed.json()["document_type"] == "REPORT"
    assert filed.json()["status"] == "PENDING_REVIEW"
