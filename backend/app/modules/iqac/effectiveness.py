"""Automatic effectiveness checks for register items raised from a PO attainment gap.

When results are published, the program's attainment of the PO is looked up in the latest
term after the gap's term that has results for it, the same figure the gap detector uses
(the mean across the program's offerings, against the strictest PO target). The verdict is
advisory: MET (now above the target), IMPROVED (up on the gap, still at or below the
target) or NOT_IMPROVED. The IQAC still decides whether the action worked.
"""
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attainment.models import POAttainmentResult
from app.modules.audit.writer import write_audit_log
from app.modules.cqi.models import POAttainmentGap
from app.modules.curriculum.models import AcademicTerm, Curriculum, SectionOffering
from app.modules.iqac.models import CqiItem

CHECKED = ("PLANNED", "IMPLEMENTED", "CLOSED")


async def program_po_attainment(
    session: AsyncSession, program_id: UUID, program_outcome_id: UUID, term_ids: list[UUID]
) -> dict[UUID, tuple[Decimal, Decimal]]:
    """Per term: (mean attainment across the program's offerings, strictest PO target)."""
    if not term_ids:
        return {}
    rows = (await session.execute(
        select(SectionOffering.academic_term_id, POAttainmentResult.attainment_pct,
               Curriculum.po_target_pct)
        .join(SectionOffering, SectionOffering.id == POAttainmentResult.section_offering_id)
        .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
        .where(
            Curriculum.program_id == program_id,
            POAttainmentResult.program_outcome_id == program_outcome_id,
            SectionOffering.academic_term_id.in_(term_ids),
        )
    )).all()
    values: dict[UUID, list[Decimal]] = {}
    targets: dict[UUID, Decimal] = {}
    for term_id, pct, target in rows:
        values.setdefault(term_id, []).append(Decimal(str(pct)))
        target = Decimal(str(target))
        targets[term_id] = max(targets.get(term_id, target), target)
    return {
        term_id: (round(sum(v) / Decimal(len(v)), 2), targets[term_id])
        for term_id, v in values.items()
    }


def verdict(baseline: Decimal, now: Decimal, target: Decimal) -> str:
    if now > target:
        return "MET"
    if now > baseline:
        return "IMPROVED"
    return "NOT_IMPROVED"


async def check_item(session: AsyncSession, item: CqiItem) -> bool:
    """Refresh one item's check. True when the result changed. Does not commit."""
    if item.po_gap_id is None or item.status not in CHECKED:
        return False
    gap = await session.get(POAttainmentGap, item.po_gap_id)
    if gap is None:
        return False
    gap_term = await session.get(AcademicTerm, gap.academic_term_id)
    later = (await session.execute(
        select(AcademicTerm.id, AcademicTerm.start_date).where(
            AcademicTerm.organization_id == gap.organization_id,
            AcademicTerm.start_date > gap_term.start_date,
        )
    )).all()
    figures = await program_po_attainment(
        session, gap.program_id, gap.program_outcome_id, [t for t, _ in later]
    )
    if not figures:
        return False
    start = dict(later)
    term_id = max(figures, key=lambda t: start[t])
    now, target = figures[term_id]
    result = verdict(Decimal(str(gap.aggregate_attainment_pct)), now, target)
    if (item.check_term_id, item.check_attainment_pct, item.check_verdict) == (
        term_id, now, result
    ):
        return False
    item.check_term_id = term_id
    item.check_attainment_pct = now
    item.check_target_pct = target
    item.check_verdict = result
    item.checked_at = datetime.now(UTC)
    term = await session.get(AcademicTerm, term_id)
    write_audit_log(
        session, entity_type="iqac_cqi_item", entity_id=item.id,
        action="IQAC_CQI_ATTAINMENT_CHECK", org_id=item.organization_id,
        extra={"term": term.name if term else None, "attainment_pct": float(now),
               "target_pct": float(target), "baseline_pct": float(gap.aggregate_attainment_pct),
               "verdict": result},
    )
    return True


async def check_program(session: AsyncSession, org_id: UUID, program_id: UUID) -> int:
    """Refresh the checks of every item about this program's PO gaps. Does not commit."""
    items = (await session.scalars(
        select(CqiItem)
        .join(POAttainmentGap, POAttainmentGap.id == CqiItem.po_gap_id)
        .where(
            CqiItem.organization_id == org_id,
            POAttainmentGap.program_id == program_id,
            CqiItem.status.in_(CHECKED),
        )
    )).all()
    changed = 0
    for item in items:
        changed += await check_item(session, item)
    return changed


async def check_organization(session: AsyncSession, org_id: UUID) -> int:
    """Refresh every gap-linked item's check in the organization. Does not commit."""
    items = (await session.scalars(
        select(CqiItem).where(
            CqiItem.organization_id == org_id, CqiItem.po_gap_id.is_not(None),
            CqiItem.status.in_(CHECKED),
        )
    )).all()
    changed = 0
    for item in items:
        changed += await check_item(session, item)
    return changed
