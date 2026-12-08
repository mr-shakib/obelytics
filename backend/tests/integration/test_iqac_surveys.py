"""IQAC step 5: stakeholder surveys answered anonymously through a public link."""
import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.iqac.models import SurveyResponse
from tests.integration.test_iqac_evidence import (  # noqa: F401  (stored is a fixture)
    _department,
    stored,
)
from tests.integration.test_iqac_work_plan import _staff

BASE = "/api/v1/iqac"
PUBLIC = "/api/v1/public/surveys"


async def _survey(client: AsyncClient, headers: dict, **fields) -> dict:
    body = {"title": "Student satisfaction 2026", "audience": "STUDENT",
            "academic_year": "2026-2027", "template": "student", **fields}
    resp = await client.post(f"{BASE}/surveys", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _answers(survey: dict, rating: int = 4) -> dict:
    out = {}
    for q in survey["questions"]:
        if q["kind"] == "RATING":
            out[q["id"]] = rating
        elif q["kind"] == "CHOICE":
            out[q["id"]] = q["options"][0]
    return out


async def test_survey_is_answered_anonymously_once_per_device(
    client: AsyncClient, db_session: AsyncSession
):
    officer, _ = await _staff(client, db_session, "IQAC Officer")
    survey = await _survey(client, officer)
    assert survey["status"] == "DRAFT" and len(survey["questions"]) == 11
    token = survey["public_token"]

    assert (await client.get(f"{PUBLIC}/{token}")).status_code == 404  # still a draft
    opened = await client.post(f"{BASE}/surveys/{survey['id']}/open", headers=officer)
    assert opened.status_code == 200, opened.text
    locked = await client.patch(f"{BASE}/surveys/{survey['id']}", headers=officer,
                                json={"questions": []})
    assert locked.status_code == 409

    public = await client.get(f"{PUBLIC}/{token}")  # no login
    assert public.status_code == 200, public.text
    assert public.json()["open"] is True and len(public.json()["questions"]) == 11

    device = uuid.uuid4().hex
    ok = await client.post(f"{PUBLIC}/{token}/responses",
                           json={"answers": _answers(survey, 4), "client_token": device})
    assert ok.status_code == 201, ok.text
    again = await client.post(f"{PUBLIC}/{token}/responses",
                              json={"answers": _answers(survey, 2), "client_token": device})
    assert again.status_code == 409
    await client.post(f"{PUBLIC}/{token}/responses",
                      json={"answers": {**_answers(survey, 2),
                                        survey["questions"][-1]["id"]: "More lab hours"},
                            "client_token": uuid.uuid4().hex})

    rating_q = survey["questions"][0]["id"]
    bad = await client.post(f"{PUBLIC}/{token}/responses",
                            json={"answers": {**_answers(survey), rating_q: 7}})
    assert bad.status_code == 422
    missing = await client.post(f"{PUBLIC}/{token}/responses", json={"answers": {}})
    assert missing.status_code == 422
    wrong_choice = await client.post(f"{PUBLIC}/{token}/responses", json={"answers": {
        **_answers(survey), survey["questions"][9]["id"]: "Maybe"}})
    assert wrong_choice.status_code == 422

    stored_rows = (await db_session.scalars(select(SurveyResponse).where(
        SurveyResponse.survey_id == uuid.UUID(survey["id"])))).all()
    assert len(stored_rows) == 2
    assert set(stored_rows[0].__table__.columns.keys()) == {
        "id", "organization_id", "survey_id", "answers", "client_token", "submitted_at"}

    results = (await client.get(f"{BASE}/surveys/{survey['id']}/results",
                                headers=officer)).json()
    assert results["survey"]["responses"] == 2
    assert results["survey"]["mean_rating"] == 3.0
    first = results["questions"][0]
    assert first["mean"] == 3.0 and first["distribution"] == [0, 1, 0, 1, 0]
    assert results["questions"][9]["distribution"] == [2, 0, 0]
    assert results["questions"][10]["comments"] == ["More lab hours"]

    closed = await client.post(f"{BASE}/surveys/{survey['id']}/close", headers=officer)
    assert closed.json()["status"] == "CLOSED"
    assert (await client.get(f"{PUBLIC}/{token}")).json()["open"] is False
    late = await client.post(f"{PUBLIC}/{token}/responses",
                             json={"answers": _answers(survey)})
    assert late.status_code == 409


async def test_only_the_iqac_runs_surveys_and_drafts_stay_private(
    client: AsyncClient, db_session: AsyncSession, stored: dict  # noqa: F811
):
    officer, _ = await _staff(client, db_session, "IQAC Officer")
    dept = await _department(db_session)
    focal, _ = await _staff(client, db_session, "Department QA Focal Person", dept.id)

    assert (await client.post(f"{BASE}/surveys", headers=focal, json={
        "title": "Not mine", "audience": "STUDENT", "academic_year": "2026-2027",
    })).status_code == 403
    draft = await _survey(client, officer)
    assert (await client.get(f"{BASE}/surveys/{draft['id']}", headers=focal)).status_code == 404

    one_option = await client.post(f"{BASE}/surveys", headers=officer, json={
        "title": "Bad", "audience": "OTHER", "academic_year": "2026-2027",
        "questions": [{"text": "Which campus?", "kind": "CHOICE", "options": ["Main"]}]})
    assert one_option.status_code == 422

    await client.post(f"{BASE}/surveys/{draft['id']}/open", headers=officer)
    listed = await client.get(f"{BASE}/surveys", headers=focal)
    assert draft["id"] in [s["id"] for s in listed.json()]

    nobody = await client.post(f"{BASE}/surveys/{draft['id']}/file", headers=officer,
                               json={"criterion_ids": []})
    assert nobody.status_code == 422
    await client.post(f"{PUBLIC}/{draft['public_token']}/responses",
                      json={"answers": _answers(draft, 5)})
    filed = await client.post(f"{BASE}/surveys/{draft['id']}/file", headers=officer,
                              json={"criterion_ids": []})
    assert filed.status_code == 201, filed.text
    assert filed.json()["document_type"] == "SURVEY"
    pdf = [body for (_, _), (body, kind) in stored.items() if kind == "application/pdf"][-1]
    assert b"mean 5.00" in pdf

    # This year's answers feed the stakeholder satisfaction part of the quality score.
    dash = (await client.get(f"{BASE}/dashboard", headers=officer)).json()
    feedback = next(c for c in dash["score"]["components"] if c["key"] == "feedback")
    if dash["academic_year"] == "2026-2027":
        assert feedback["value"] is not None
