"""The public result page finds a student by ID as people type it.

Exact IDs match first; otherwise dashes, spaces and leading zeros are ignored, because
spreadsheets drop the 0 of 0242… IDs and people drop the dashes. An ID that would match
two students after that matches none.
"""
import random

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import Student
from tests.conftest import TEST_ORG_ID
from tests.integration.test_integrity_audit import _scenario

URL = "/api/v1/public/student-results"


def _digits(n: int) -> str:
    return "".join(random.choice("0123456789") for _ in range(n))


async def test_public_lookup_ignores_leading_zero_and_dashes(
    client: AsyncClient, db_session: AsyncSession
):
    s = await _scenario(db_session, [])
    new_style = "0" + "9" + _digits(14)               # e.g. 0242220005101353
    old_style = f"9{_digits(2)}-15-{_digits(5)}"      # e.g. 221-15-4891
    twin_a = f"8{_digits(8)}"
    twin_b = "0" + twin_a                             # same digits once zeros are ignored
    for number in (new_style, old_style, twin_a, twin_b):
        db_session.add(Student(organization_id=TEST_ORG_ID, student_id_number=number,
                               full_name=f"Lookup {number}", program_id=s["program_id"],
                               batch_id=s["batch_id"]))
    await db_session.commit()

    async def found(uid: str) -> str | None:
        resp = await client.get(URL, params={"uid": uid})
        return resp.json()["student_id_number"] if resp.status_code == 200 else None

    assert await found(new_style) == new_style
    assert await found(new_style[1:]) == new_style            # the 0 a spreadsheet dropped
    assert await found(old_style) == old_style
    assert await found(old_style.replace("-", "")) == old_style
    assert await found(f" {old_style.replace('-', ' ')} ") == old_style
    assert await found(twin_a) == twin_a                       # exact match wins
    assert await found("00" + twin_a) is None                  # two students fit: none shown
    assert await found("---") is None
