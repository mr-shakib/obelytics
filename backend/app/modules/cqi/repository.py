from uuid import UUID

from sqlalchemy import Select, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cqi.models import COAttainmentGap, POAttainmentGap
from app.modules.cqi.scope import GapScope, taught_or_led_by
from app.modules.curriculum.models import Curriculum, SectionOffering


class COGapRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def scoped(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
        status: str | None = None,
    ) -> Select:
        # Program and term live on the offering, not the gap — join to filter.
        stmt = (
            select(COAttainmentGap)
            .join(SectionOffering, SectionOffering.id == COAttainmentGap.section_offering_id)
            .join(Curriculum, Curriculum.id == SectionOffering.curriculum_id)
            .where(COAttainmentGap.organization_id == scope.org_id)
        )
        if scope.program_ids is not None:
            stmt = stmt.where(Curriculum.program_id.in_(scope.program_ids))
        if scope.teacher_user_id is not None:
            stmt = stmt.where(taught_or_led_by(scope.teacher_user_id))
        if status is not None:
            stmt = stmt.where(COAttainmentGap.status == status)
        if academic_term_id is not None:
            stmt = stmt.where(SectionOffering.academic_term_id == academic_term_id)
        if program_id is not None:
            stmt = stmt.where(Curriculum.program_id == program_id)
        return stmt

    async def list_gaps(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
        status: str | None = None,
    ) -> list[COAttainmentGap]:
        stmt = self.scoped(scope, program_id, academic_term_id, status).order_by(
            COAttainmentGap.detected_at.desc()
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_by_offering(
        self, scope: GapScope, section_offering_id: UUID
    ) -> list[COAttainmentGap]:
        stmt = (
            self.scoped(scope)
            .where(COAttainmentGap.section_offering_id == section_offering_id)
            .order_by(COAttainmentGap.attainment_pct.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get(self, scope: GapScope, gap_id: UUID) -> COAttainmentGap | None:
        stmt = self.scoped(scope).where(COAttainmentGap.id == gap_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def count_by_status(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
    ) -> dict[str, int]:
        stmt = self.scoped(scope, program_id, academic_term_id).with_only_columns(
            COAttainmentGap.status, func.count()
        ).group_by(COAttainmentGap.status)
        rows = (await self._session.execute(stmt)).all()
        return {status: count for status, count in rows}


class POGapRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def scoped(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
        status: str | None = None,
    ) -> Select:
        stmt = select(POAttainmentGap).where(POAttainmentGap.organization_id == scope.org_id)
        if not scope.sees_program_gaps:
            stmt = stmt.where(false())
        if scope.program_ids is not None:
            stmt = stmt.where(POAttainmentGap.program_id.in_(scope.program_ids))
        if program_id is not None:
            stmt = stmt.where(POAttainmentGap.program_id == program_id)
        if academic_term_id is not None:
            stmt = stmt.where(POAttainmentGap.academic_term_id == academic_term_id)
        if status is not None:
            stmt = stmt.where(POAttainmentGap.status == status)
        return stmt

    async def list_gaps(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
        status: str | None = None,
    ) -> list[POAttainmentGap]:
        stmt = self.scoped(scope, program_id, academic_term_id, status).order_by(
            POAttainmentGap.detected_at.desc()
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get(self, scope: GapScope, gap_id: UUID) -> POAttainmentGap | None:
        stmt = self.scoped(scope).where(POAttainmentGap.id == gap_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def count_by_status(
        self,
        scope: GapScope,
        program_id: UUID | None = None,
        academic_term_id: UUID | None = None,
    ) -> dict[str, int]:
        stmt = self.scoped(scope, program_id, academic_term_id).with_only_columns(
            POAttainmentGap.status, func.count()
        ).group_by(POAttainmentGap.status)
        rows = (await self._session.execute(stmt)).all()
        return {status: count for status, count in rows}
