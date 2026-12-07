"""IQAC step 2: the work plan (annual plan, activities, owners, progress, proof)."""
import random
import uuid
from datetime import date, timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.iam.models import User
from app.modules.notification.models import Notification
from tests.conftest import TEST_ORG_ID
from tests.integration.test_iqac_evidence import (  # noqa: F401  (stored is a fixture)
    _criteria,
    _department,
    _framework,
    _upload,
    stored,
)

BASE = "/api/v1/iqac"


async def _staff(client: AsyncClient, db: AsyncSession, role_name: str, department_id=None):
    """A signed-in member of staff with one role: (headers, user id)."""
    from app.core.security import hash_password
    from app.modules.iam.models import PasswordCredential, Role, UserRoleAssignment

    role = (await db.execute(select(Role).where(
        Role.organization_id == TEST_ORG_ID, Role.name == role_name,
    ))).scalar_one()
    sfx = uuid.uuid4().hex[:8]
    email = f"plan.{sfx}@staff.example.edu"
    user = User(organization_id=TEST_ORG_ID, email=email, full_name=f"{role_name} {sfx}",
                employee_id=f"P{sfx}", status="ACTIVE", department_id=department_id)
    db.add(user)
    await db.flush()
    db.add(PasswordCredential(user_id=user.id, hashed_password=hash_password("Staff@123"),
                              must_change_password=False))
    db.add(UserRoleAssignment(user_id=user.id, role_id=role.id, scope_type="GLOBAL"))
    await db.commit()
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "Staff@123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}, user.id


def _year() -> str:
    start = random.randint(3000, 9000)
    return f"{start}-{start + 1}"


async def _plan(client: AsyncClient, headers: dict) -> dict:
    resp = await client.post(f"{BASE}/plans", headers=headers,
                             json={"title": "IQAC annual plan", "academic_year": _year()})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _activity(client: AsyncClient, headers: dict, plan_id: str, **fields) -> dict:
    body = {"title": "Run the stakeholder survey",
            "due_date": (date.today() + timedelta(days=60)).isoformat(), **fields}
    resp = await client.post(f"{BASE}/plans/{plan_id}/activities", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_plan_is_written_approved_and_owners_are_told(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict
):
    dept = await _department(db_session)
    officer, _ = await _staff(client, db_session, "IQAC Officer")
    director, _ = await _staff(client, db_session, "IQAC Director")
    _, focal_id = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    fw = await _framework(client, auth_headers, criteria=2)
    c1, c2 = [c["id"] for c in _criteria(fw)]

    plan = await _plan(client, officer)
    assert plan["status"] == "DRAFT" and plan["can_manage"] is True
    same_year = await client.post(f"{BASE}/plans", headers=officer,
                                  json={"title": "Again", "academic_year": plan["academic_year"]})
    assert same_year.status_code == 409

    empty = await client.post(f"{BASE}/plans/{plan['id']}/approve", headers=director)
    assert empty.status_code == 409

    activity = await _activity(client, officer, plan["id"], owner_user_id=str(focal_id),
                               department_id=str(dept.id), criterion_ids=[c2, c1, c1])
    assert [c["code"] for c in activity["criteria"]] == ["1-1", "1-2"]
    assert activity["status"] == "PLANNED" and activity["overdue"] is False
    assigned = (await db_session.scalars(select(Notification).where(
        Notification.recipient_user_id == focal_id,
        Notification.notification_type == "IQAC_ACTIVITY_ASSIGNED",
    ))).all()
    assert len(assigned) == 1

    # Officers write the plan; only the Director approves it.
    assert (await client.post(f"{BASE}/plans/{plan['id']}/approve",
                              headers=officer)).status_code == 403
    approved = await client.post(f"{BASE}/plans/{plan['id']}/approve", headers=director)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approved_by_name"].startswith("IQAC Director")
    told = await db_session.scalar(select(Notification.id).where(
        Notification.recipient_user_id == focal_id,
        Notification.notification_type == "IQAC_PLAN_APPROVED",
    ))
    assert told is not None

    # After approval an activity is cancelled, not deleted.
    gone = await client.delete(f"{BASE}/activities/{activity['id']}", headers=officer)
    assert gone.status_code == 409


async def test_owner_reports_progress_and_done_needs_proof(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict  # noqa: F811
):
    dept = await _department(db_session)
    focal, focal_id = await _staff(client, db_session, "Department QA Focal Person", dept.id)
    plan = await _plan(client, auth_headers)
    activity = await _activity(client, auth_headers, plan["id"], owner_user_id=str(focal_id))

    early = await client.post(f"{BASE}/activities/{activity['id']}/progress", headers=focal,
                              json={"status": "IN_PROGRESS"})
    assert early.status_code == 409  # the plan is still a draft
    await client.post(f"{BASE}/plans/{plan['id']}/approve", headers=auth_headers)

    started = await client.post(f"{BASE}/activities/{activity['id']}/progress", headers=focal,
                                json={"status": "IN_PROGRESS", "note": "Survey form drafted"})
    assert started.status_code == 200, started.text
    assert started.json()["progress_note"] == "Survey form drafted"

    no_proof = await client.post(f"{BASE}/activities/{activity['id']}/progress", headers=focal,
                                 json={"status": "DONE"})
    assert no_proof.status_code == 422

    doc = (await _upload(client, focal, title="Stakeholder survey results")).json()
    attached = await client.put(f"{BASE}/activities/{activity['id']}/evidence", headers=focal,
                                json={"document_ids": [doc["id"], doc["id"]]})
    assert attached.status_code == 200, attached.text
    assert [d["title"] for d in attached.json()["evidence"]] == ["Stakeholder survey results"]

    done = await client.post(f"{BASE}/activities/{activity['id']}/progress", headers=focal,
                             json={"status": "DONE", "note": "212 responses"})
    assert done.status_code == 200
    assert done.json()["status"] == "DONE" and done.json()["completed_at"]
    actions = [h["action"] for h in done.json()["history"]]
    assert actions[:3] == ["IQAC_ACTIVITY_PROGRESS", "IQAC_ACTIVITY_EVIDENCE",
                           "IQAC_ACTIVITY_PROGRESS"]

    keep = await client.put(f"{BASE}/activities/{activity['id']}/evidence", headers=focal,
                            json={"document_ids": []})
    assert keep.status_code == 409

    detail = (await client.get(f"{BASE}/plans/{plan['id']}", headers=auth_headers)).json()
    assert detail["counts"]["done"] == 1 and detail["counts"]["progress_pct"] == 100.0


async def test_only_the_owner_department_or_iqac_report_progress(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict
):
    dept_a = await _department(db_session)
    dept_b = await _department(db_session)
    focal_a, _ = await _staff(client, db_session, "Department QA Focal Person", dept_a.id)
    focal_b, _ = await _staff(client, db_session, "Department QA Focal Person", dept_b.id)
    reviewer, _ = await _staff(client, db_session, "External Reviewer")
    plan = await _plan(client, auth_headers)
    activity = await _activity(client, auth_headers, plan["id"], department_id=str(dept_a.id))
    await client.post(f"{BASE}/plans/{plan['id']}/approve", headers=auth_headers)

    ok = await client.post(f"{BASE}/activities/{activity['id']}/progress", headers=focal_a,
                           json={"status": "IN_PROGRESS"})
    assert ok.status_code == 200
    other = await client.post(f"{BASE}/activities/{activity['id']}/progress", headers=focal_b,
                              json={"status": "PLANNED"})
    assert other.status_code == 403

    # Everyone with IQAC access reads the plan; only the IQAC writes it.
    seen = await client.get(f"{BASE}/plans/{plan['id']}", headers=reviewer)
    assert seen.status_code == 200
    assert seen.json()["can_manage"] is False
    assert seen.json()["activities"][0]["can_update"] is False
    assert (await client.post(f"{BASE}/plans", headers=focal_a,
                              json={"title": "x", "academic_year": _year()})).status_code == 403
    assert (await client.post(f"{BASE}/plans/{plan['id']}/activities", headers=focal_a, json={
        "title": "x", "due_date": date.today().isoformat()})).status_code == 403

    mine = await client.get(f"{BASE}/plans/{plan['id']}", headers=focal_b,
                            params={"mine": "true"})
    assert mine.json()["activities"] == []
    mine = await client.get(f"{BASE}/plans/{plan['id']}", headers=focal_a,
                            params={"mine": "true"})
    assert [a["id"] for a in mine.json()["activities"]] == [activity["id"]]


async def test_cancelling_needs_a_reason_and_overdue_is_flagged(
    client: AsyncClient, auth_headers: dict
):
    plan = await _plan(client, auth_headers)
    late = await _activity(client, auth_headers, plan["id"], title="Moderation audit",
                           due_date=(date.today() - timedelta(days=5)).isoformat())
    dropped = await _activity(client, auth_headers, plan["id"], title="Library survey")
    draft_only = await _activity(client, auth_headers, plan["id"], title="Typo")
    assert late["overdue"] is True

    deleted = await client.delete(f"{BASE}/activities/{draft_only['id']}", headers=auth_headers)
    assert deleted.status_code == 204
    await client.post(f"{BASE}/plans/{plan['id']}/approve", headers=auth_headers)

    bare = await client.post(f"{BASE}/activities/{dropped['id']}/progress", headers=auth_headers,
                             json={"status": "CANCELLED"})
    assert bare.status_code == 422
    cancelled = await client.post(
        f"{BASE}/activities/{dropped['id']}/progress", headers=auth_headers,
        json={"status": "CANCELLED", "note": "Merged into the stakeholder survey"},
    )
    assert cancelled.status_code == 200

    detail = (await client.get(f"{BASE}/plans/{plan['id']}", headers=auth_headers)).json()
    assert detail["counts"] == {"total": 2, "planned": 1, "in_progress": 0, "done": 0,
                                "cancelled": 1, "overdue": 1, "progress_pct": 0.0}
    overdue = await client.get(f"{BASE}/plans/{plan['id']}", headers=auth_headers,
                               params={"overdue": "true"})
    assert [a["title"] for a in overdue.json()["activities"]] == ["Moderation audit"]


async def test_plan_shows_on_criteria_and_suggests_activities_for_gaps(
    client: AsyncClient, auth_headers: dict, stored: dict  # noqa: F811
):
    fw = await _framework(client, auth_headers, criteria=3)
    c1, c2, c3 = [c["id"] for c in _criteria(fw)]
    doc = (await _upload(client, auth_headers, (c3,))).json()
    await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=auth_headers, json={})
    plan = await _plan(client, auth_headers)
    await _activity(client, auth_headers, plan["id"], criterion_ids=[c1])

    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    planned = {c["code"]: c["planned"] for c in _criteria(fw_now)}
    assert planned == {"1-1": 1, "1-2": 0, "1-3": 0}
    assert fw_now["unplanned_gaps"] == 1  # 1-2: missing, nobody working on it

    due = (date.today() + timedelta(days=120)).isoformat()
    suggested = await client.post(f"{BASE}/plans/{plan['id']}/suggest", headers=auth_headers,
                                  json={"framework_id": fw["id"], "due_date": due})
    assert suggested.status_code == 200, suggested.text
    assert suggested.json()["created"] == 1
    titles = [a["title"] for a in suggested.json()["plan"]["activities"]]
    assert any(t.startswith(f"Collect evidence for {fw['code']} 1-2") for t in titles)
    again = await client.post(f"{BASE}/plans/{plan['id']}/suggest", headers=auth_headers,
                              json={"framework_id": fw["id"], "due_date": due})
    assert again.json()["created"] == 0

    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    assert fw_now["unplanned_gaps"] == 0
    on_criterion = await client.get(f"{BASE}/criteria/{c1}/activities", headers=auth_headers)
    assert [a["title"] for a in on_criterion.json()] == ["Run the stakeholder survey"]


async def test_closed_plan_is_read_only(client: AsyncClient, auth_headers: dict):
    plan = await _plan(client, auth_headers)
    activity = await _activity(client, auth_headers, plan["id"])
    early_close = await client.post(f"{BASE}/plans/{plan['id']}/close", headers=auth_headers)
    assert early_close.status_code == 409
    await client.post(f"{BASE}/plans/{plan['id']}/approve", headers=auth_headers)
    closed = await client.post(f"{BASE}/plans/{plan['id']}/close", headers=auth_headers)
    assert closed.json()["status"] == "CLOSED" and closed.json()["can_manage"] is False
    assert (await client.patch(f"{BASE}/activities/{activity['id']}", headers=auth_headers,
                               json={"title": "x"})).status_code == 409
    assert (await client.post(f"{BASE}/activities/{activity['id']}/progress",
                              headers=auth_headers,
                              json={"status": "IN_PROGRESS"})).status_code == 409
    assert (await client.post(f"{BASE}/plans/{plan['id']}/activities", headers=auth_headers,
                              json={"title": "x", "due_date": date.today().isoformat()})
            ).status_code == 409


async def test_owner_must_have_iqac_access_and_dates_make_sense(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict
):
    plan = await _plan(client, auth_headers)
    teacher = await db_session.scalar(select(User.id).where(
        User.email == "test_teacher@obelytics-test.com"))
    resp = await client.post(f"{BASE}/plans/{plan['id']}/activities", headers=auth_headers, json={
        "title": "x", "due_date": date.today().isoformat(), "owner_user_id": str(teacher)})
    assert resp.status_code == 422
    resp = await client.post(f"{BASE}/plans/{plan['id']}/activities", headers=auth_headers, json={
        "title": "x", "due_date": date.today().isoformat(),
        "start_date": (date.today() + timedelta(days=3)).isoformat()})
    assert resp.status_code == 422

    _, officer_id = await _staff(client, db_session, "IQAC Officer")
    people = (await client.get(f"{BASE}/people", headers=auth_headers)).json()
    ids = {p["id"] for p in people}
    assert str(officer_id) in ids and str(teacher) not in ids

    activity = await _activity(client, auth_headers, plan["id"])
    moved = await client.patch(f"{BASE}/activities/{activity['id']}", headers=auth_headers,
                               json={"owner_user_id": str(officer_id),
                                     "due_date": (date.today() + timedelta(days=9)).isoformat()})
    assert moved.status_code == 200, moved.text
    assert moved.json()["owner_name"].startswith("IQAC Officer")
