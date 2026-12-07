"""IQAC step 1: quality frameworks (BAC) and the evidence repository."""
import uuid
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.iam.models import User
from app.modules.iqac import bac
from app.modules.iqac.models import EvidenceDocument
from app.modules.org.models import Department
from tests.conftest import TEST_ORG_ID

BASE = "/api/v1/iqac"


@pytest.fixture
def stored(monkeypatch) -> dict:
    """Stand-in for Cloudinary: remembers what was stored instead of uploading it."""
    files: dict = {}

    async def put_object(bucket, key, body, content_type):
        files[(bucket, key)] = (body, content_type)

    monkeypatch.setattr("app.core.storage.put_object", put_object)
    return files


async def _department(db: AsyncSession) -> Department:
    sfx = uuid.uuid4().hex[:6]
    dept = Department(organization_id=TEST_ORG_ID, name=f"IQAC Dept {sfx}", short_name=f"Q{sfx}")
    db.add(dept)
    await db.commit()
    return dept


async def _login_as(
    client: AsyncClient, db: AsyncSession, role_name: str, department_id=None
) -> dict:
    from app.core.security import hash_password
    from app.modules.iam.models import PasswordCredential, Role, UserRoleAssignment

    role = (await db.execute(select(Role).where(
        Role.organization_id == TEST_ORG_ID, Role.name == role_name,
    ))).scalar_one()
    sfx = uuid.uuid4().hex[:8]
    email = f"iqac.{sfx}@staff.example.edu"
    user = User(organization_id=TEST_ORG_ID, email=email, full_name=f"{role_name} {sfx}",
                employee_id=f"Q{sfx}", status="ACTIVE", department_id=department_id)
    db.add(user)
    await db.flush()
    db.add(PasswordCredential(user_id=user.id, hashed_password=hash_password("Staff@123"),
                              must_change_password=False))
    db.add(UserRoleAssignment(user_id=user.id, role_id=role.id, scope_type="GLOBAL"))
    await db.commit()
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "Staff@123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _framework(client: AsyncClient, headers: dict, criteria: int = 3) -> dict:
    """A small framework of its own, so coverage figures don't mix with other tests'."""
    code = f"T{uuid.uuid4().hex[:6].upper()}"
    fw = await client.post(f"{BASE}/frameworks", headers=headers,
                           json={"code": code, "name": f"Test framework {code}"})
    assert fw.status_code == 201, fw.text
    fw = await client.post(f"{BASE}/frameworks/{fw.json()['id']}/standards", headers=headers,
                           json={"code": "1", "title": "Governance"})
    std_id = fw.json()["standard_list"][0]["id"]
    for i in range(1, criteria + 1):
        fw = await client.post(f"{BASE}/standards/{std_id}/criteria", headers=headers,
                               json={"code": f"1-{i}", "title": f"Criterion {i}"})
        assert fw.status_code == 201, fw.text
    return fw.json()


def _criteria(fw: dict) -> list[dict]:
    return [c for s in fw["standard_list"] for c in s["criteria"]]


def _coverage(fw: dict) -> dict[str, str]:
    return {c["code"]: c["coverage"] for c in _criteria(fw)}


async def _upload(
    client: AsyncClient, headers: dict, criterion_ids=(), body: bytes | None = None, **fields
):
    body = body if body is not None else f"%PDF-1.4 synthetic {uuid.uuid4()}".encode()
    data = {"title": "Sexual harassment policy", "document_type": "POLICY", **fields}
    if criterion_ids:
        data["criterion_ids"] = ",".join(criterion_ids)
    return await client.post(
        f"{BASE}/evidence", headers=headers, data=data,
        files={"file": (fields.get("filename", "policy.pdf"), body, "application/pdf")},
    )


async def test_bac_template_installs_ten_standards_once(
    client: AsyncClient, auth_headers: dict
):
    listed = await client.get(f"{BASE}/frameworks", headers=auth_headers)
    if not any(f["code"] == "BAC" for f in listed.json()):
        resp = await client.post(f"{BASE}/frameworks/bac", headers=auth_headers)
        assert resp.status_code == 201, resp.text
    again = await client.post(f"{BASE}/frameworks/bac", headers=auth_headers)
    assert again.status_code == 409

    listed = await client.get(f"{BASE}/frameworks", headers=auth_headers)
    [summary] = [f for f in listed.json() if f["code"] == "BAC"]
    fw = (await client.get(f"{BASE}/frameworks/{summary['id']}", headers=auth_headers)).json()
    assert fw["standards"] == 10
    assert fw["criteria"] == bac.criteria_count() == 66
    assert [s["code"] for s in fw["standard_list"]] == [str(i) for i in range(1, 11)]
    s5 = fw["standard_list"][4]
    assert s5["title"] == "Teaching, Learning and Assessment"
    # Natural order: 5-10 comes after 5-9.
    assert [c["code"] for c in s5["criteria"]][-2:] == ["5-9", "5-10"]
    assert all(c["guidance"] for c in _criteria(fw))


async def test_focal_person_uploads_iqac_verifies_and_criteria_are_met(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers)
    c1, c2, _ = [c["id"] for c in _criteria(fw)]
    dept = await _department(db_session)
    focal = await _login_as(client, db_session, "Department QA Focal Person", dept.id)
    officer = await _login_as(client, db_session, "IQAC Officer")
    reviewer = await _login_as(client, db_session, "External Reviewer")

    resp = await _upload(client, focal, (c1, c2, c1), academic_year="2025-2026")
    assert resp.status_code == 201, resp.text
    doc = resp.json()
    assert doc["status"] == "PENDING_REVIEW"
    assert doc["department_id"] == str(dept.id)  # filed under the focal person's department
    assert sorted(c["code"] for c in doc["criteria"]) == ["1-1", "1-2"]  # no duplicate link
    assert [v["version_no"] for v in doc["versions"]] == [1]
    [(bucket, key)] = stored
    assert bucket == "iqac" and key.endswith(".pdf")

    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    assert _coverage(fw_now) == {"1-1": "PENDING", "1-2": "PENDING", "1-3": "MISSING"}

    # External reviewers see verified evidence only.
    hidden = await client.get(f"{BASE}/evidence/{doc['id']}", headers=reviewer)
    assert hidden.status_code == 404
    fw_seen = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=reviewer)).json()
    assert _coverage(fw_seen)["1-1"] == "MISSING"

    verified = await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=officer,
                                 json={"note": "Matches the approved policy"})
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "VERIFIED"

    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=reviewer)).json()
    assert _coverage(fw_now) == {"1-1": "MET", "1-2": "MET", "1-3": "MISSING"}
    assert fw_now["met"] == 2 and fw_now["missing"] == 1
    assert fw_now["readiness_pct"] == pytest.approx(66.7)

    seen = await client.get(f"{BASE}/evidence/{doc['id']}", headers=reviewer)
    assert seen.status_code == 200
    actions = [h["action"] for h in seen.json()["history"]]
    assert actions == ["IQAC_EVIDENCE_VERIFIED", "IQAC_EVIDENCE_UPLOADED"]

    link = await client.get(f"{BASE}/evidence/{doc['id']}/download", headers=reviewer)
    assert link.status_code == 200
    assert link.json()["filename"] == "policy.pdf"
    assert "/raw/upload/" in link.json()["url"]


async def test_uploader_cannot_verify_their_own_version(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    officer = await _login_as(client, db_session, "IQAC Officer")
    director = await _login_as(client, db_session, "IQAC Director")
    doc = (await _upload(client, officer)).json()

    own = await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=officer, json={})
    assert own.status_code == 403
    other = await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=director, json={})
    assert other.status_code == 200
    twice = await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=director, json={})
    assert twice.status_code == 409


async def test_new_version_goes_back_to_review(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers, criteria=1)
    [c1] = [c["id"] for c in _criteria(fw)]
    dept = await _department(db_session)
    focal = await _login_as(client, db_session, "Department QA Focal Person", dept.id)
    officer = await _login_as(client, db_session, "IQAC Officer")
    doc = (await _upload(client, focal, (c1,))).json()
    await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=officer, json={})

    resp = await client.post(
        f"{BASE}/evidence/{doc['id']}/versions", headers=focal, data={"note": "2026 revision"},
        files={"file": ("policy-2026.pdf", f"v2 {uuid.uuid4()}".encode(), "application/pdf")},
    )
    assert resp.status_code == 201, resp.text
    doc = resp.json()
    assert doc["status"] == "PENDING_REVIEW"
    assert doc["current_version"] == 2 and doc["filename"] == "policy-2026.pdf"
    assert [v["version_no"] for v in doc["versions"]] == [2, 1]
    assert doc["versions"][0]["note"] == "2026 revision"
    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=officer)).json()
    assert _coverage(fw_now) == {"1-1": "PENDING"}

    # Earlier versions stay downloadable.
    v1 = doc["versions"][1]["id"]
    old = await client.get(f"{BASE}/evidence/{doc['id']}/download", headers=focal,
                           params={"version_id": v1})
    assert old.json()["filename"] == "policy.pdf"


async def test_the_same_file_is_not_stored_twice(
    client: AsyncClient, auth_headers: dict, stored: dict
):
    body = f"%PDF minutes {uuid.uuid4()}".encode()
    first = await _upload(client, auth_headers, body=body, title="IQAC meeting minutes")
    assert first.status_code == 201
    again = await _upload(client, auth_headers, body=body, title="Minutes, again")
    assert again.status_code == 409
    assert "IQAC meeting minutes" in again.json()["detail"]
    same_doc = await client.post(
        f"{BASE}/evidence/{first.json()['id']}/versions", headers=auth_headers,
        files={"file": ("m.pdf", body, "application/pdf")},
    )
    assert same_doc.status_code == 409
    assert len(stored) == 1


async def test_one_document_links_to_many_criteria(
    client: AsyncClient, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers)
    c1, c2, c3 = [c["id"] for c in _criteria(fw)]
    doc = (await _upload(client, auth_headers, (c1,))).json()

    resp = await client.put(f"{BASE}/evidence/{doc['id']}/criteria", headers=auth_headers,
                            json={"criterion_ids": [c2, c3, c3]})
    assert resp.status_code == 200, resp.text
    assert [c["code"] for c in resp.json()["criteria"]] == ["1-2", "1-3"]
    change = resp.json()["history"][0]
    assert change["action"] == "IQAC_LINKS_CHANGED"
    assert change["detail"] == {"added": ["1-2", "1-3"], "removed": ["1-1"]}

    by_criterion = await client.get(f"{BASE}/evidence", headers=auth_headers,
                                    params={"criterion_id": c3})
    assert [d["id"] for d in by_criterion.json()] == [doc["id"]]

    # A criterion with evidence linked can't be deleted.
    gone = await client.delete(f"{BASE}/criteria/{c3}", headers=auth_headers)
    assert gone.status_code == 409
    gone = await client.delete(f"{BASE}/criteria/{c1}", headers=auth_headers)
    assert gone.status_code == 200
    assert [c["code"] for c in _criteria(gone.json())] == ["1-2", "1-3"]


async def test_rejected_and_expired_evidence_do_not_count(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers)
    c1, c2, c3 = [c["id"] for c in _criteria(fw)]
    focal = await _login_as(client, db_session, "Department QA Focal Person",
                            (await _department(db_session)).id)
    officer = await _login_as(client, db_session, "IQAC Officer")

    rejected = (await _upload(client, focal, (c1,))).json()
    short = await client.post(f"{BASE}/evidence/{rejected['id']}/reject", headers=officer,
                              json={"reason": "no"})
    assert short.status_code == 422
    resp = await client.post(f"{BASE}/evidence/{rejected['id']}/reject", headers=officer,
                             json={"reason": "Unsigned draft; upload the approved copy"})
    assert resp.json()["status"] == "REJECTED"
    assert resp.json()["review_note"] == "Unsigned draft; upload the approved copy"

    past = (date.today() - timedelta(days=3)).isoformat()
    expired = (await _upload(client, focal, (c2,), valid_until=past)).json()
    await client.post(f"{BASE}/evidence/{expired['id']}/verify", headers=officer, json={})

    soon = (date.today() + timedelta(days=20)).isoformat()
    expiring = (await _upload(client, focal, (c3,), valid_until=soon)).json()
    await client.post(f"{BASE}/evidence/{expiring['id']}/verify", headers=officer, json={})

    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=officer)).json()
    assert _coverage(fw_now) == {"1-1": "MISSING", "1-2": "EXPIRED", "1-3": "MET"}
    counts = {c["code"]: c["counts"] for c in _criteria(fw_now)}
    assert counts["1-1"]["rejected"] == 1 and counts["1-2"]["expired"] == 1

    listed = await client.get(f"{BASE}/evidence", headers=officer, params={"expiry": "EXPIRING"})
    assert expiring["id"] in [d["id"] for d in listed.json()]
    detail = await client.get(f"{BASE}/evidence/{expiring['id']}", headers=officer)
    assert detail.json()["expiry"] == "EXPIRING"


async def test_two_documents_needed_when_the_criterion_says_so(
    client: AsyncClient, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers, criteria=1)
    [crit] = _criteria(fw)
    await client.patch(f"{BASE}/criteria/{crit['id']}", headers=auth_headers,
                       json={"min_evidence": 2})
    first = (await _upload(client, auth_headers, (crit["id"],))).json()
    await client.post(f"{BASE}/evidence/{first['id']}/verify", headers=auth_headers, json={})
    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    assert _coverage(fw_now) == {"1-1": "PARTIAL"}
    second = (await _upload(client, auth_headers, (crit["id"],))).json()
    await client.post(f"{BASE}/evidence/{second['id']}/verify", headers=auth_headers, json={})
    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    assert _coverage(fw_now) == {"1-1": "MET"}


async def test_department_coverage_counts_its_own_and_institution_evidence(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers)
    c1, c2, c3 = [c["id"] for c in _criteria(fw)]
    dept_a = await _department(db_session)
    dept_b = await _department(db_session)
    for crit, dept in ((c1, dept_a.id), (c2, dept_b.id), (c3, None)):
        extra = {"department_id": str(dept)} if dept else {}
        doc = (await _upload(client, auth_headers, (crit,), **extra)).json()
        await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=auth_headers, json={})

    whole = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    assert _coverage(whole) == {"1-1": "MET", "1-2": "MET", "1-3": "MET"}
    only_a = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers,
                               params={"department_id": str(dept_a.id)})).json()
    assert _coverage(only_a) == {"1-1": "MET", "1-2": "MISSING", "1-3": "MET"}


async def test_focal_person_works_only_on_their_department(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    dept_a = await _department(db_session)
    dept_b = await _department(db_session)
    focal_a = await _login_as(client, db_session, "Department QA Focal Person", dept_a.id)
    focal_b = await _login_as(client, db_session, "Department QA Focal Person", dept_b.id)

    # Asking for another department files it under their own all the same.
    doc = (await _upload(client, focal_a, department_id=str(dept_b.id))).json()
    assert doc["department_id"] == str(dept_a.id)

    assert (await client.get(f"{BASE}/evidence/{doc['id']}", headers=focal_b)).status_code == 404
    listed = await client.get(f"{BASE}/evidence", headers=focal_b)
    assert doc["id"] not in [d["id"] for d in listed.json()]

    moved = await client.patch(f"{BASE}/evidence/{doc['id']}", headers=focal_a,
                               json={"department_id": str(dept_b.id)})
    assert moved.status_code == 403
    renamed = await client.patch(f"{BASE}/evidence/{doc['id']}", headers=focal_a,
                                 json={"title": "Grievance policy", "academic_year": "2025-26"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Grievance policy"
    assert (await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=focal_a,
                              json={})).status_code == 403

    # Once verified, everyone may read it, but only its own department may change it.
    await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=auth_headers, json={})
    seen = await client.get(f"{BASE}/evidence/{doc['id']}", headers=focal_b)
    assert seen.status_code == 200 and seen.json()["can_edit"] is False
    blocked = await client.patch(f"{BASE}/evidence/{doc['id']}", headers=focal_b,
                                 json={"title": "x"})
    assert blocked.status_code == 403


async def test_external_reviewer_is_read_only(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, stored: dict
):
    reviewer = await _login_as(client, db_session, "External Reviewer")
    me = (await client.get(f"{BASE}/me", headers=reviewer)).json()
    assert me == {**me, "can_upload": False, "can_review": False, "can_manage_framework": False}
    assert (await _upload(client, reviewer)).status_code == 403
    assert (await client.post(f"{BASE}/frameworks", headers=reviewer,
                              json={"code": "X", "name": "X"})).status_code == 403
    assert (await client.get(f"{BASE}/frameworks", headers=reviewer)).status_code == 200
    assert stored == {}


async def test_people_without_iqac_access_are_kept_out(
    client: AsyncClient, teacher_auth_headers: dict
):
    assert (await client.get(f"{BASE}/frameworks", headers=teacher_auth_headers)).status_code == 403
    assert (await client.get(f"{BASE}/evidence", headers=teacher_auth_headers)).status_code == 403


async def test_coordinator_uploads_but_does_not_verify(
    client: AsyncClient, pc_auth_headers: dict, auth_headers: dict, stored: dict
):
    doc = await _upload(client, pc_auth_headers)
    assert doc.status_code == 201
    resp = await client.post(f"{BASE}/evidence/{doc.json()['id']}/verify",
                             headers=pc_auth_headers, json={})
    assert resp.status_code == 403
    assert (await client.post(f"{BASE}/frameworks", headers=pc_auth_headers,
                              json={"code": "PCX", "name": "x"})).status_code == 403


async def test_bad_files_are_refused_and_storage_failure_saves_nothing(
    client: AsyncClient, db_session: AsyncSession, auth_headers: dict, monkeypatch
):
    exe = await _upload(client, auth_headers, filename="setup.exe")
    assert exe.status_code == 422
    empty = await _upload(client, auth_headers, body=b"")
    assert empty.status_code == 422
    bad_type = await _upload(client, auth_headers, document_type="MEME")
    assert bad_type.status_code == 422

    async def broken(*args, **kwargs):
        raise RuntimeError("Cloudinary is down")

    monkeypatch.setattr("app.core.storage.put_object", broken)
    title = f"Doomed {uuid.uuid4()}"
    resp = await _upload(client, auth_headers, title=title)
    assert resp.status_code == 502
    left = await db_session.scalar(
        select(EvidenceDocument.id).where(EvidenceDocument.title == title)
    )
    assert left is None


async def test_archived_documents_leave_the_repository(
    client: AsyncClient, auth_headers: dict, stored: dict
):
    fw = await _framework(client, auth_headers, criteria=1)
    [crit] = _criteria(fw)
    doc = (await _upload(client, auth_headers, (crit["id"],))).json()
    await client.post(f"{BASE}/evidence/{doc['id']}/verify", headers=auth_headers, json={})
    assert (await client.delete(f"{BASE}/evidence/{doc['id']}",
                                headers=auth_headers)).status_code == 204
    assert (await client.get(f"{BASE}/evidence/{doc['id']}",
                             headers=auth_headers)).status_code == 404
    fw_now = (await client.get(f"{BASE}/frameworks/{fw['id']}", headers=auth_headers)).json()
    assert _coverage(fw_now) == {"1-1": "MISSING"}


async def test_download_link_is_signed_and_expires_when_api_keys_are_set(
    client: AsyncClient, auth_headers: dict, stored: dict, monkeypatch
):
    from app.core.config import settings

    doc = (await _upload(client, auth_headers)).json()
    monkeypatch.setattr(settings, "CLOUDINARY_API_KEY", "123456")
    monkeypatch.setattr(settings, "CLOUDINARY_API_SECRET", "test-secret")
    link = await client.get(f"{BASE}/evidence/{doc['id']}/download", headers=auth_headers)
    url = link.json()["url"]
    assert url.startswith("https://api.cloudinary.com/v1_1/")
    assert "/raw/download?" in url and "signature=" in url and "expires_at=" in url
