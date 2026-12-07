"""Who may see which CQI gaps.

Coordinators (holders of ``cqi.gap.waive``) see every gap in their programs; a
coordinator with no program assignment sees the whole organization, as Super Admins
do. Everyone else with ``cqi.read`` (section teachers, module leaders) sees only the
CO gaps of sections they teach or lead, and no program-level PO gaps.
"""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import exists, or_

from app.modules.curriculum.models import (
    FacultyAssignment,
    ModuleLeaderAssignment,
    SectionOffering,
)
from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse


@dataclass(frozen=True)
class GapScope:
    org_id: UUID
    # None: every program in the organization.
    program_ids: tuple[UUID, ...] | None = None
    # Set: only sections this user teaches or leads, and no PO gaps.
    teacher_user_id: UUID | None = None
    can_waive: bool = False

    @property
    def sees_program_gaps(self) -> bool:
        return self.teacher_user_id is None


def scope_for(user: User, manifest: PermissionManifestResponse) -> GapScope:
    if manifest.is_super_admin:
        return GapScope(user.organization_id, can_waive=True)
    if "cqi.gap.waive" in manifest.permissions:
        programs = tuple(manifest.program_ids) or None
        return GapScope(user.organization_id, program_ids=programs, can_waive=True)
    return GapScope(user.organization_id, teacher_user_id=user.id)


def taught_or_led_by(user_id: UUID):
    """SectionOffering rows the user teaches, or leads as module leader."""
    teaches = exists().where(
        FacultyAssignment.section_offering_id == SectionOffering.id,
        FacultyAssignment.user_id == user_id,
        FacultyAssignment.removed_at.is_(None),
    )
    leads = exists().where(
        ModuleLeaderAssignment.batch_id == SectionOffering.batch_id,
        ModuleLeaderAssignment.academic_term_id == SectionOffering.academic_term_id,
        ModuleLeaderAssignment.course_id == SectionOffering.course_id,
        ModuleLeaderAssignment.user_id == user_id,
        ModuleLeaderAssignment.removed_at.is_(None),
    )
    return or_(teaches, leads)
