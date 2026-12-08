"""Electives live in the curriculum's elective pool; a semester says how many it has.

A core course needs a semester. An elective may have none (it is in the pool) and can be
offered to a batch in any semester; the batch's semester page then lists it as an
elective, and lists a course the curriculum puts in another semester as OTHER.
"""
import uuid

from httpx import AsyncClient

from tests.integration.test_course_code_per_curriculum import _course
from tests.integration.test_curriculum_flow import _create_course_type, _create_program


async def test_elective_pool_and_semester_elective_slots(client: AsyncClient, auth_headers):
    ct_id = await _create_course_type(client, auth_headers)
    program_id = await _create_program(client, auth_headers)
    s = uuid.uuid4().hex[:5]
    curr = await client.post(
        "/api/v1/curricula",
        headers=auth_headers,
        json={"program_id": program_id, "name": f"Pool Curr {s}", "effective_year": 2024},
    )
    curr_id = curr.json()["id"]
    terms = await client.post(
        f"/api/v1/curricula/{curr_id}/terms",
        headers=auth_headers,
        json=[{"term_number": 1, "name": "Semester 1", "elective_slots": 1},
              {"term_number": 2, "name": "Semester 2"}],
    )
    assert terms.status_code == 201, terms.text
    term1, term2 = (t["id"] for t in terms.json())
    assert [t["elective_slots"] for t in terms.json()] == [1, 0]

    core = (await _course(client, auth_headers, ct_id, f"PC{s}", "Core Course")).json()["id"]
    later = (await _course(client, auth_headers, ct_id, f"PL{s}", "Later Core")).json()["id"]
    elective = (await _course(client, auth_headers, ct_id, f"PE{s}", "Pool Elective")).json()["id"]
    unused = (await _course(client, auth_headers, ct_id, f"PU{s}", "Unused Elective")).json()["id"]
    slots_url = f"/api/v1/curricula/{curr_id}/course-slots"

    no_term = await client.post(slots_url, headers=auth_headers, json={"course_id": core})
    assert no_term.status_code == 422, "a core course needs a semester"
    for course_id, term_id in ((core, term1), (later, term2)):
        ok = await client.post(slots_url, headers=auth_headers,
                               json={"course_id": course_id, "curriculum_term_definition_id": term_id})
        assert ok.status_code == 201, ok.text
    pooled = await client.post(slots_url, headers=auth_headers,
                               json={"course_id": elective, "is_elective": True})
    assert pooled.status_code == 201, pooled.text
    assert pooled.json()["curriculum_term_definition_id"] is None

    # An elective placed in a semester can be moved to the pool; a core course cannot.
    placed = await client.post(slots_url, headers=auth_headers, json={
        "course_id": unused, "is_elective": True, "curriculum_term_definition_id": term2})
    moved = await client.patch(f"{slots_url}/{placed.json()['id']}", headers=auth_headers,
                               json={"is_elective": True, "curriculum_term_definition_id": None})
    assert moved.status_code == 200, moved.text
    assert moved.json()["curriculum_term_definition_id"] is None
    core_slot = next(x for x in (await client.get(slots_url, headers=auth_headers)).json()
                     if x["course_id"] == core)
    refused = await client.patch(f"{slots_url}/{core_slot['id']}", headers=auth_headers,
                                 json={"is_elective": False, "curriculum_term_definition_id": None})
    assert refused.status_code == 422

    slots2 = await client.patch(f"/api/v1/curricula/{curr_id}/terms/{term2}", headers=auth_headers,
                                json={"elective_slots": 2})
    assert slots2.status_code == 200 and slots2.json()["elective_slots"] == 2

    batch = await client.post(
        "/api/v1/batches",
        headers=auth_headers,
        json={"curriculum_id": curr_id, "name": f"Pool Batch {s}", "start_date": "2032-01-01",
              "term_system": "SEMESTER", "num_semesters": 2},
    )
    assert batch.status_code == 201, batch.text
    batch_id = batch.json()["id"]
    first_term = batch.json()["term_calendar"][0]["academic_term_id"]
    url = f"/api/v1/batches/{batch_id}/terms/{first_term}/offerings"
    for course_id in (elective, later):
        offered = await client.post(url, headers=auth_headers,
                                    json={"course_id": course_id, "section_name": "A"})
        assert offered.status_code == 201, offered.text

    rows = {r["code"]: r for r in (await client.get(url, headers=auth_headers)).json()}
    assert rows[f"PC{s}"]["placement"] == "CORE" and rows[f"PC{s}"]["offerings"] == []
    assert rows[f"PE{s}"]["placement"] == "ELECTIVE" and rows[f"PE{s}"]["is_elective"]
    assert [o["section_name"] for o in rows[f"PE{s}"]["offerings"]] == ["A"]
    assert rows[f"PU{s}"]["placement"] == "ELECTIVE" and rows[f"PU{s}"]["offerings"] == []
    assert rows[f"PL{s}"]["placement"] == "OTHER"
    assert list(rows) == [f"PC{s}", f"PE{s}", f"PU{s}", f"PL{s}"]

    plan = (await client.get(f"/api/v1/batches/{batch_id}/semester-plan",
                             headers=auth_headers)).json()
    first = plan[0]
    assert first["elective_slots"] == 1
    assert [c["code"] for c in first["courses"]] == [f"PC{s}", f"PL{s}", f"PE{s}"]
