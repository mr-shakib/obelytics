"""Who may see and change which IQAC evidence.

- Reviewers (``iqac.evidence.verify``: IQAC Director, IQAC Officer, Super Admin) see and
  manage every document in the organization.
- Uploaders (``iqac.evidence.upload``: Department QA Focal Persons) manage the documents
  of their own department and the ones they own; they see those, and every verified
  document.
- Everyone else with ``iqac.read`` (External Reviewers) sees verified documents only.

Work plan: ``iqac.plan.manage`` (IQAC Director, IQAC Officer) writes plans and
activities, ``iqac.plan.approve`` (IQAC Director) approves a plan. An activity's owner,
and the QA focal person of its department, report its progress and attach evidence.
Everyone with IQAC access reads the plan.

CQI register and meetings: ``iqac.cqi.manage`` (IQAC Director, IQAC Officer) raises,
reviews and closes items and runs meetings. An item's owner, and the QA focal person of
its department, plan it and report it implemented.
"""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_

from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse
from app.modules.iqac.models import EvidenceDocument

READ = "iqac.read"
UPLOAD = "iqac.evidence.upload"
VERIFY = "iqac.evidence.verify"
MANAGE = "iqac.framework.manage"
PLAN_MANAGE = "iqac.plan.manage"
PLAN_APPROVE = "iqac.plan.approve"
CQI_MANAGE = "iqac.cqi.manage"
SURVEY_MANAGE = "iqac.survey.manage"


@dataclass(frozen=True)
class IqacAccess:
    org_id: UUID
    user_id: UUID
    department_id: UUID | None
    can_upload: bool = False
    can_review: bool = False
    can_manage_framework: bool = False
    # Super Admins may verify a document they uploaded themselves; nobody else may.
    may_self_review: bool = False
    # Work plan: write plans and activities; approve a plan.
    can_manage_plan: bool = False
    can_approve_plan: bool = False
    # CQI register and meetings: raise, review and close items; run meetings.
    can_manage_cqi: bool = False
    # Stakeholder surveys: write, open and close them; read and file the results.
    can_manage_surveys: bool = False

    def visible(self):
        """SQL filter: the documents this user may see."""
        if self.can_review:
            return EvidenceDocument.organization_id == self.org_id
        conditions = [EvidenceDocument.status == "VERIFIED"]
        if self.can_upload:
            conditions.extend(self._own_conditions())
        return (EvidenceDocument.organization_id == self.org_id) & or_(*conditions)

    def _own_conditions(self):
        own = [EvidenceDocument.owner_user_id == self.user_id]
        if self.department_id is not None:
            own.append(EvidenceDocument.department_id == self.department_id)
        return own

    def can_edit(self, doc: EvidenceDocument) -> bool:
        if doc.organization_id != self.org_id:
            return False
        if self.can_review:
            return True
        if not self.can_upload:
            return False
        return doc.owner_user_id == self.user_id or (
            self.department_id is not None and doc.department_id == self.department_id
        )

    def can_see(self, doc: EvidenceDocument) -> bool:
        return doc.organization_id == self.org_id and (
            self.can_review or doc.status == "VERIFIED" or self.can_edit(doc)
        )


def access_for(user: User, manifest: PermissionManifestResponse) -> IqacAccess:
    if manifest.is_super_admin:
        return IqacAccess(
            user.organization_id, user.id, user.department_id,
            can_upload=True, can_review=True, can_manage_framework=True, may_self_review=True,
            can_manage_plan=True, can_approve_plan=True, can_manage_cqi=True,
            can_manage_surveys=True,
        )
    perms = set(manifest.permissions)
    return IqacAccess(
        user.organization_id,
        user.id,
        user.department_id,
        can_upload=UPLOAD in perms or VERIFY in perms,
        can_review=VERIFY in perms,
        can_manage_framework=MANAGE in perms,
        can_manage_plan=PLAN_MANAGE in perms,
        can_approve_plan=PLAN_APPROVE in perms,
        can_manage_cqi=CQI_MANAGE in perms,
        can_manage_surveys=SURVEY_MANAGE in perms,
    )
