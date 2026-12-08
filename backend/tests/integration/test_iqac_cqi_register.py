"""IQAC step 3: the CQI register (item lifecycle, PO gaps) and IQAC meetings."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cqi.models import POAttainmentGap
from app.modules.curriculum.models import AcademicTerm
from app.modules.iqac.models import EvidenceDocument
from app.modules.notification.models import Notification
from app.modules.obe.models import ProgramOutcome
from app.modules.org.models import Program
from tests.conftest import TEST_ORG_ID
from tests.integration.test_iqac_evidence import (  # noqa: F401  (stored is a fixture)
    _criteria,
    _department,
    _framework,
    _upload,
    stored,
)
from tests.integration.test_iqac_work_plan import _staff

BASE = "/api/v1/iqac"


async def _item(client: AsyncClient, headers: dict, **fields) -> dict:
    body = {"title": "Course files are incomplete in two departments", **fields}
    resp = await client.post(f"{BASE}/cqi", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _po_gap(db: AsyncSession) -> POAttainmentGap:
    """A synthetic PO gap in the test organization."""
    sfx = uuid.uuid4().hex[:8]
    full = int(uuid.uuid4().hex, 16)
    dept = await _department(db)
    program = Program(
        organization_id=TEST_ORG_ID, department_id=dept.id, title=f"IQAC Program {sfx}",
        acronym=f"IP{sfx}", program_type="UNDERGRADUATE", minimum_duration_semesters=8,
        total_credits=136, study_mode="FULL_TIME",
    )
    term = AcademicTerm(
        organization_id=TEST_ORG_ID, name=f"Term {sfx}", year=5000 + (full % 900),
        season=["FALL", "SPRING", "SUMMER", "WINTER"][(full >> 32) % 4],
        start_date=date(2026, 1, 1), end_date=date(2026, 6, 30),
    )
    db.add_all([program, term])
    await db.flush()
    po = ProgramOutcome(organization_id=TEST_ORG_ID, program_id=program.id, code="PO3",
                        statement="Design solutions for complex problems.", order_index=3)
    db.add(po)
    await db.flush()
    gap = POAttainmentGap(
        organization_id=TEST_ORG_ID, program_id=program.id, academic_term_id=term.id,
        program_outcome_id=po.id, aggregate_attainment_pct=Decimal("41.50"),
        threshold_pct=Decimal("50.00"), contributing_offering_count=4,
        attained_offering_count=1, status="OPEN",
    )
    db.add(gap)
    await db.commit()
    return gap


async def _gap_status(db: AsyncSession, gap_id) -> str:
    return (await db.execute(
        select(POAttainmentGap.status).where(POAttainmentGap.id == gap_id)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def test_item_runs_its_lifecycle_and_a_failed_review_starts_a_new_cycle(
    client: AsyncClient, db_session: AsyncSession, stored: dict  # noqa: F811
):
    dept = await _department(db_session)
    officer, _ = await _staff(client, db_session, "IQAC Officer")
    director, _ = await _staff(client, db_session, "IQAC Director")
    focal, focal_id = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    other_dept = await _department(db_session)
    outsider, _ = await _staff(client, db_session, "Department QA Focal Person", other_dept.id)
    fw = await _framework(client, director, criteria=2)
    c1, c2 = [c["id"] for c in _criteria(fw)]

    item = await _item(client, officer, source="AUDIT", department_id=str(dept.id),
                       owner_user_id=str(focal_id), criterion_ids=[c2, c1])
    assert item["ref"].startswith("CQI-") and item["status"] == "IDENTIFIED"
    assert item["source"] == "AUDIT" and item["cycle"] == 1
    assert [c["code"] for c in item["criteria"]] == ["1-1", "1-2"]
    assigned = await db_session.scalar(select(Notification.id).where(
        Notification.recipient_user_id == focal_id,
        Notification.notification_type == "IQAC_CQI_ASSIGNED",
    ))
    assert assigned is not None

    # The owner plans; a focal person of another department may not.
    plan = {"root_cause": "No one checks course files before the semester ends",
            "action_plan": "Department QA focal person checks every file in week 12"}
    assert (await client.post(f"{BASE}/cqi/{item['id']}/plan", headers=outsider,
                              json=plan)).status_code == 403
    no_due = await client.post(f"{BASE}/cqi/{item['id']}/plan", headers=focal, json=plan)
    assert no_due.status_code == 422
    due = (date.today() + timedelta(days=30)).isoformat()
    planned = await client.post(f"{BASE}/cqi/{item['id']}/plan", headers=focal,
                                json={**plan, "due_date": due})
    assert planned.status_code == 200, planned.text
    assert planned.json()["status"] == "PLANNED" and planned.json()["can_work"] is True

    # Implemented needs evidence attached first.
    early = await client.post(f"{BASE}/cqi/{item['id']}/implemented", headers=focal, json={})
    assert early.status_code == 422
    doc = (await _upload(client, focal, title="Course file checklist, week 12")).json()
    attached = await client.put(f"{BASE}/cqi/{item['id']}/evidence", headers=focal,
                                json={"document_ids": [doc["id"]]})
    assert [d["title"] for d in attached.json()["evidence"]] == ["Course file checklist, week 12"]
    done = await client.post(f"{BASE}/cqi/{item['id']}/implemented", headers=focal,
                             json={"note": "All 48 files checked"})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "IMPLEMENTED" and done.json()["can_work"] is False

    # Only the IQAC reviews effectiveness.
    review = {"effective": False, "note": "Spot check found 6 files still incomplete"}
    assert (await client.post(f"{BASE}/cqi/{item['id']}/review", headers=focal,
                              json=review)).status_code == 403
    again = await client.post(f"{BASE}/cqi/{item['id']}/review", headers=director, json=review)
    assert again.status_code == 200, again.text
    body = again.json()
    assert body["status"] == "PLANNED" and body["cycle"] == 2
    assert body["effectiveness"] == "NOT_EFFECTIVE"
    told = await db_session.scalar(select(Notification.id).where(
        Notification.recipient_user_id == focal_id,
        Notification.notification_type == "IQAC_CQI_NOT_EFFECTIVE",
    ))
    assert told is not None

    await client.post(f"{BASE}/cqi/{item['id']}/plan", headers=focal,
                      json={"root_cause": "The checklist missed lab files",
                            "action_plan": "Add lab files to the checklist and re-check"})
    await client.post(f"{BASE}/cqi/{item['id']}/implemented", headers=focal, json={})
    closed = await client.post(f"{BASE}/cqi/{item['id']}/review", headers=director,
                               json={"effective": True, "note": "Re-check found every file"})
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "CLOSED" and closed.json()["closed_at"]
    assert closed.json()["reviewed_by_name"].startswith("IQAC Director")
    assert closed.json()["can_manage"] is False

    history = [h["action"] for h in closed.json()["history"]]
    assert history[0] == "IQAC_CQI_EFFECTIVE" and history[-1] == "IQAC_CQI_RAISED"
    assert "IQAC_CQI_NOT_EFFECTIVE" in history

    locked = await client.post(f"{BASE}/cqi/{item['id']}/drop", headers=officer,
                               json={"reason": "No longer needed"})
    assert locked.status_code == 409

    mine = await client.get(f"{BASE}/cqi", headers=focal, params={"mine": "true"})
    assert item["id"] in [i["id"] for i in mine.json()]
    counts = (await client.get(f"{BASE}/cqi/counts", headers=officer)).json()
    assert counts["closed"] >= 1 and counts["not_effective_reviews"] >= 1


async def test_only_the_iqac_raises_items_and_owners_do_not_review_their_own(
    client: AsyncClient, db_session: AsyncSession, stored: dict  # noqa: F811
):
    coordinator, _ = await _staff(client, db_session, "Program Coordinator")
    officer, officer_id = await _staff(client, db_session, "IQAC Officer")
    resp = await client.post(f"{BASE}/cqi", headers=coordinator, json={"title": "Not allowed"})
    assert resp.status_code == 403
    me = await client.get(f"{BASE}/me", headers=officer)
    assert me.json()["can_manage_cqi"] is True

    item = await _item(client, officer, owner_user_id=str(officer_id),
                       due_date=(date.today() + timedelta(days=10)).isoformat())
    await client.post(f"{BASE}/cqi/{item['id']}/plan", headers=officer,
                      json={"root_cause": "Root cause here", "action_plan": "Action plan here"})
    doc = (await _upload(client, officer, title="Proof of the action")).json()
    await client.put(f"{BASE}/cqi/{item['id']}/evidence", headers=officer,
                     json={"document_ids": [doc["id"]]})
    await client.post(f"{BASE}/cqi/{item['id']}/implemented", headers=officer, json={})
    own = await client.post(f"{BASE}/cqi/{item['id']}/review", headers=officer,
                            json={"effective": True, "note": "Looks done to me"})
    assert own.status_code == 403

    gap_source = await client.post(f"{BASE}/cqi", headers=officer,
                                   json={"title": "Gap without a gap", "source": "ATTAINMENT_GAP"})
    assert gap_source.status_code == 422


async def test_item_raised_from_a_po_gap_marks_it_addressed_until_dropped(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict
):
    gap = await _po_gap(db_session)
    candidates = await client.get(f"{BASE}/cqi/gap-candidates", headers=auth_headers)
    assert str(gap.id) in [c["id"] for c in candidates.json()]

    item = await _item(client, auth_headers, title="PO3 below target", po_gap_id=str(gap.id),
                       source="OTHER")
    assert item["source"] == "ATTAINMENT_GAP"
    assert item["po_gap"]["po_code"] == "PO3" and item["po_gap"]["attainment_pct"] == 41.5
    assert await _gap_status(db_session, gap.id) == "ADDRESSED"
    candidates = await client.get(f"{BASE}/cqi/gap-candidates", headers=auth_headers)
    assert str(gap.id) not in [c["id"] for c in candidates.json()]

    dropped = await client.post(f"{BASE}/cqi/{item['id']}/drop", headers=auth_headers,
                                json={"reason": "Merged into the curriculum review item"})
    assert dropped.status_code == 200, dropped.text
    assert dropped.json()["status"] == "DROPPED"
    assert await _gap_status(db_session, gap.id) == "OPEN"


async def test_meeting_decisions_become_items_and_minutes_are_filed_as_evidence(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict  # noqa: F811
):
    dept = await _department(db_session)
    officer, officer_id = await _staff(client, db_session, "IQAC Officer")
    focal, focal_id = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    stranger, _ = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    fw = await _framework(client, auth_headers, criteria=1)
    [crit] = [c["id"] for c in _criteria(fw)]

    created = await client.post(f"{BASE}/meetings", headers=officer, json={
        "title": "IQAC committee, third meeting", "meeting_type": "IQAC_COMMITTEE",
        "held_on": date.today().isoformat(), "location": "Board room",
        "agenda": "1. Course file audit\n2. Survey plan",
        "attendee_user_ids": [str(officer_id), str(focal_id), str(focal_id)],
    })
    assert created.status_code == 201, created.text
    meeting = created.json()
    assert meeting["status"] == "SCHEDULED" and meeting["attendees"] == 2

    # A scheduled meeting is seen by the IQAC and its attendees only.
    assert (await client.get(f"{BASE}/meetings/{meeting['id']}", headers=focal)).status_code == 200
    assert (await client.get(f"{BASE}/meetings/{meeting['id']}",
                             headers=stranger)).status_code == 404

    decided = await client.post(f"{BASE}/meetings/{meeting['id']}/decisions", headers=officer,
                                json={"title": "Audit course files in week 12",
                                      "owner_user_id": str(focal_id), "source": "AUDIT"})
    assert decided.status_code == 201, decided.text
    [decision] = decided.json()["decision_items"]
    assert decision["source"] == "MEETING"
    assert decision["meeting_title"] == "IQAC committee, third meeting"

    no_minutes = await client.post(f"{BASE}/meetings/{meeting['id']}/finalize", headers=officer,
                                   json={"criterion_ids": [crit]})
    assert no_minutes.status_code == 422
    await client.patch(f"{BASE}/meetings/{meeting['id']}", headers=officer,
                       json={"minutes": "The committee reviewed the course file audit."})
    final = await client.post(f"{BASE}/meetings/{meeting['id']}/finalize", headers=officer,
                              json={"file_as_evidence": True, "criterion_ids": [crit]})
    assert final.status_code == 200, final.text
    body = final.json()
    assert body["status"] == "FINALIZED" and body["can_manage"] is False
    doc = await db_session.get(EvidenceDocument, uuid.UUID(body["minutes_document_id"]))
    assert doc.document_type == "MINUTES" and doc.status == "PENDING_REVIEW"
    pdf = [body for (_, key), (body, kind) in stored.items() if kind == "application/pdf"][-1]
    assert pdf.startswith(b"%PDF") and b"CQI-" in pdf

    # Final minutes are locked, and everyone with IQAC access may read them.
    assert (await client.patch(f"{BASE}/meetings/{meeting['id']}", headers=officer,
                               json={"minutes": "Changed"})).status_code == 409
    assert (await client.get(f"{BASE}/meetings/{meeting['id']}",
                             headers=stranger)).status_code == 200


async def test_a_meeting_is_finalized_only_once_held(
    client: AsyncClient, auth_headers: dict
):
    future = (date.today() + timedelta(days=3)).isoformat()
    meeting = (await client.post(f"{BASE}/meetings", headers=auth_headers, json={
        "title": "Next quality review", "meeting_type": "QA_REVIEW", "held_on": future,
    })).json()
    await client.patch(f"{BASE}/meetings/{meeting['id']}", headers=auth_headers,
                       json={"minutes": "Written early"})
    resp = await client.post(f"{BASE}/meetings/{meeting['id']}/finalize", headers=auth_headers,
                             json={"file_as_evidence": False})
    assert resp.status_code == 409
