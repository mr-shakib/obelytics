"""
Run: python -m scripts.recompute_attainment [--org <organization id>] [--dry-run]

Recomputes CO/PO attainment, and with it the CQI gaps, for every section whose
result is published. Run once after deploying the change that lets the engine read
the marksheet: sections published before it have no attainment rows, so they have no
gaps either. Safe to run again — the engine and the gap detector are idempotent, and
waived gaps keep their waivers. Marks are not touched.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from uuid import UUID

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.modules.assessment.models import ResultPublication
from app.modules.attainment.engine import AttainmentEngine
from app.modules.cqi.models import COAttainmentGap, POAttainmentGap


async def _gap_counts(session) -> tuple[int, int]:
    co = await session.scalar(select(func.count()).select_from(COAttainmentGap))
    po = await session.scalar(select(func.count()).select_from(POAttainmentGap))
    return co or 0, po or 0


async def main(org_id: UUID | None, dry_run: bool) -> None:
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        stmt = select(ResultPublication.section_offering_id, ResultPublication.organization_id).where(
            ResultPublication.status == "PUBLISHED"
        )
        if org_id is not None:
            stmt = stmt.where(ResultPublication.organization_id == org_id)
        published = (await session.execute(stmt)).all()
        before = await _gap_counts(session)
        print(f"{len(published)} published sections; gaps before: CO {before[0]}, PO {before[1]}")

        attainment = AttainmentEngine(session)
        for i, (offering_id, offering_org) in enumerate(published, 1):
            await attainment.compute_for_section_offering(offering_id, offering_org)
            if i % 50 == 0:
                if not dry_run:
                    await session.commit()
                print(f"  {i} sections done")

        after = await _gap_counts(session)
        print(f"gaps after: CO {after[0]}, PO {after[1]}")
        if dry_run:
            await session.rollback()
            print("dry run: rolled back")
        else:
            await session.commit()

    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--org", type=UUID, default=None, help="only this organization")
    parser.add_argument("--dry-run", action="store_true", help="compute, report, roll back")
    args = parser.parse_args()
    asyncio.run(main(args.org, args.dry_run))
