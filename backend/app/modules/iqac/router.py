import re
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_any_permission, require_permission
from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse
from app.modules.iqac.access import (
    CQI_MANAGE,
    MANAGE,
    PLAN_APPROVE,
    PLAN_MANAGE,
    READ,
    SURVEY_MANAGE,
    UPLOAD,
    VERIFY,
    IqacAccess,
    access_for,
)
from app.modules.iqac.cqi_register import CqiRegisterService, MeetingService
from app.modules.iqac.dashboard import DashboardService, academic_year_of
from app.modules.iqac.effectiveness import check_organization
from app.modules.iqac.exceptions import IqacError
from app.modules.iqac.models import QualityCriterion
from app.modules.iqac.schemas import (
    ACADEMIC_YEAR_PATTERN,
    ActivityCreate,
    ActivityDetail,
    ActivityEvidenceUpdate,
    ActivityProgress,
    ActivityResponse,
    ActivityUpdate,
    AnnualReportFile,
    CqiCounts,
    CqiDrop,
    CqiEvidenceUpdate,
    CqiImplemented,
    CqiItemCreate,
    CqiItemDetail,
    CqiItemResponse,
    CqiItemUpdate,
    CqiPlanInput,
    CqiReview,
    CriterionCreate,
    CriterionUpdate,
    DepartmentAccreditation,
    DepartmentOption,
    DownloadLink,
    EvidenceCounts,
    EvidenceDetail,
    EvidenceLinksUpdate,
    EvidenceReject,
    EvidenceResponse,
    EvidenceUpdate,
    EvidenceVerify,
    FacultyDetail,
    FacultySummary,
    FrameworkCreate,
    FrameworkDetail,
    FrameworkSummary,
    FrameworkUpdate,
    GapCandidate,
    IqacDashboard,
    IqacMe,
    MeetingCreate,
    MeetingDetail,
    MeetingFinalize,
    MeetingSummary,
    MeetingUpdate,
    Person,
    PlanCreate,
    PlanDetail,
    PlanSummary,
    PlanUpdate,
    PublicSubmission,
    PublicSurvey,
    StandardCreate,
    StandardUpdate,
    SuggestFromGaps,
    SuggestResult,
    SurveyCreate,
    SurveyDetail,
    SurveyFile,
    SurveyResults,
    SurveySummary,
    SurveyTemplate,
    SurveyUpdate,
)
from app.modules.iqac.service import MAX_FILE_BYTES, IqacService
from app.modules.iqac.structure import StructureService
from app.modules.iqac.surveys import SurveyService
from app.modules.iqac.workplan import WorkPlanService

router = APIRouter(prefix="/iqac", tags=["IQAC"])

# Anyone who works with IQAC evidence may read it; the gate for reading is any IQAC code.
_read_gate = require_any_permission(
    READ, UPLOAD, VERIFY, MANAGE, PLAN_MANAGE, PLAN_APPROVE, CQI_MANAGE, SURVEY_MANAGE
)
_manage_gate = require_permission(MANAGE)


def _reader(
    manifest: Annotated[PermissionManifestResponse, Depends(_read_gate)],
    user: Annotated[User, Depends(get_current_user)],
) -> IqacAccess:
    return access_for(user, manifest)


def _manager(
    manifest: Annotated[PermissionManifestResponse, Depends(_manage_gate)],
    user: Annotated[User, Depends(get_current_user)],
) -> IqacAccess:
    return access_for(user, manifest)


_Reader = Annotated[IqacAccess, Depends(_reader)]
_Manager = Annotated[IqacAccess, Depends(_manager)]
_Db = Annotated[AsyncSession, Depends(get_db)]

_Status = Annotated[str | None, Query(pattern="^(PENDING_REVIEW|VERIFIED|REJECTED)$")]
_Expiry = Annotated[str | None, Query(pattern="^(EXPIRED|EXPIRING)$")]


async def _call(coro):
    try:
        return await coro
    except IqacError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


async def _read_file(file: UploadFile) -> bytes:
    body = await file.read(MAX_FILE_BYTES + 1)
    if len(body) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB",
        )
    return body


def _uuid_list(raw: str | None) -> list[UUID]:
    if not raw or not raw.strip():
        return []
    try:
        return [UUID(part.strip()) for part in raw.split(",") if part.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="criterion_ids must be UUIDs") from exc


@router.get("/me", response_model=IqacMe)
async def iqac_me(access: _Reader):
    """What the signed-in user may do in the IQAC module."""
    return IqacMe(
        can_upload=access.can_upload, can_review=access.can_review,
        can_manage_framework=access.can_manage_framework, department_id=access.department_id,
        can_manage_plan=access.can_manage_plan, can_approve_plan=access.can_approve_plan,
        can_manage_cqi=access.can_manage_cqi, can_manage_surveys=access.can_manage_surveys,
    )


@router.get("/departments", response_model=list[DepartmentOption])
async def iqac_departments(access: _Reader, db: _Db):
    """The organization's active departments, for filing and filtering evidence."""
    return await IqacService(db).departments(access)


# ── Faculties and departments ─────────────────────────────────────────────────

@router.get("/faculties", response_model=list[FacultySummary])
async def list_faculties(access: _Reader, db: _Db):
    """Every faculty with its BAETE and BAC readiness. Departments without a faculty are
    listed together under the id "unassigned"."""
    return await StructureService(db).faculties(access)


@router.get("/faculties/{faculty_id}", response_model=FacultyDetail)
async def get_faculty(faculty_id: str, access: _Reader, db: _Db):
    """A faculty's departments, each with its programs and BAETE and BAC readiness."""
    return await _call(StructureService(db).faculty(access, faculty_id))


@router.get("/departments/{department_id}/accreditation", response_model=DepartmentAccreditation)
async def get_department_accreditation(department_id: UUID, access: _Reader, db: _Db):
    """A department's BAC standards and, for its engineering programs, BAETE criteria and
    PO attainment, each criterion with the department's evidence coverage."""
    return await _call(StructureService(db).department(access, department_id))


# ── Frameworks ────────────────────────────────────────────────────────────────

@router.get("/frameworks", response_model=list[FrameworkSummary])
async def list_frameworks(access: _Reader, db: _Db, department_id: UUID | None = None):
    return await IqacService(db).list_frameworks(access, department_id)


@router.post("/frameworks/bac", response_model=FrameworkDetail, status_code=201)
async def install_bac(access: _Manager, db: _Db):
    """Install the BAC standards and criteria for this organization (once)."""
    return await _call(IqacService(db).install_bac(access))


@router.post("/frameworks/baete", response_model=FrameworkDetail, status_code=201)
async def install_baete(access: _Manager, db: _Db):
    """Install the BAETE criteria (for engineering programs) for this organization (once)."""
    return await _call(IqacService(db).install_baete(access))


@router.post("/frameworks", response_model=FrameworkDetail, status_code=201)
async def create_framework(data: FrameworkCreate, access: _Manager, db: _Db):
    return await _call(IqacService(db).create_framework(access, data))


@router.get("/frameworks/{framework_id}", response_model=FrameworkDetail)
async def get_framework(
    framework_id: UUID, access: _Reader, db: _Db, department_id: UUID | None = None
):
    """Standards and criteria, each criterion with its evidence coverage."""
    return await _call(IqacService(db).framework_detail(access, framework_id, department_id))


@router.patch("/frameworks/{framework_id}", response_model=FrameworkDetail)
async def update_framework(framework_id: UUID, data: FrameworkUpdate, access: _Manager, db: _Db):
    return await _call(IqacService(db).update_framework(access, framework_id, data))


@router.post("/frameworks/{framework_id}/standards", response_model=FrameworkDetail,
             status_code=201)
async def add_standard(framework_id: UUID, data: StandardCreate, access: _Manager, db: _Db):
    return await _call(IqacService(db).add_standard(access, framework_id, data))


@router.patch("/standards/{standard_id}", response_model=FrameworkDetail)
async def update_standard(standard_id: UUID, data: StandardUpdate, access: _Manager, db: _Db):
    return await _call(IqacService(db).update_standard(access, standard_id, data))


@router.delete("/standards/{standard_id}", response_model=FrameworkDetail)
async def delete_standard(standard_id: UUID, access: _Manager, db: _Db):
    return await _call(IqacService(db).delete_standard(access, standard_id))


@router.post("/standards/{standard_id}/criteria", response_model=FrameworkDetail,
             status_code=201)
async def add_criterion(standard_id: UUID, data: CriterionCreate, access: _Manager, db: _Db):
    return await _call(IqacService(db).add_criterion(access, standard_id, data))


@router.patch("/criteria/{criterion_id}", response_model=FrameworkDetail)
async def update_criterion(criterion_id: UUID, data: CriterionUpdate, access: _Manager, db: _Db):
    return await _call(IqacService(db).update_criterion(access, criterion_id, data))


@router.delete("/criteria/{criterion_id}", response_model=FrameworkDetail)
async def delete_criterion(criterion_id: UUID, access: _Manager, db: _Db):
    return await _call(IqacService(db).delete_criterion(access, criterion_id))


# ── Evidence ──────────────────────────────────────────────────────────────────

@router.get("/evidence", response_model=list[EvidenceResponse])
async def list_evidence(
    access: _Reader,
    db: _Db,
    evidence_status: Annotated[_Status, Query(alias="status")] = None,
    department_id: UUID | None = None,
    criterion_id: UUID | None = None,
    document_type: str | None = None,
    expiry: _Expiry = None,
    q: str | None = None,
):
    return await IqacService(db).list_evidence(
        access, status=evidence_status, department_id=department_id,
        criterion_id=criterion_id, document_type=document_type, expiry=expiry, q=q,
    )


@router.get("/evidence/counts", response_model=EvidenceCounts)
async def evidence_counts(access: _Reader, db: _Db, department_id: UUID | None = None):
    """Document counts, for one department's own documents when `department_id` is given."""
    return await IqacService(db).counts(access, department_id)


@router.post("/evidence", response_model=EvidenceDetail, status_code=201)
async def upload_evidence(
    access: _Reader,
    db: _Db,
    file: Annotated[UploadFile, File(description="The evidence document")],
    title: Annotated[str, Form()],
    document_type: Annotated[str, Form()],
    description: Annotated[str | None, Form()] = None,
    department_id: Annotated[UUID | None, Form()] = None,
    academic_year: Annotated[str | None, Form()] = None,
    valid_until: Annotated[date | None, Form()] = None,
    criterion_ids: Annotated[str | None, Form(description="Comma-separated criterion ids")] = None,
):
    if not access.can_upload:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="You may not upload evidence")
    if academic_year and not re.match(ACADEMIC_YEAR_PATTERN, academic_year.strip()):
        raise HTTPException(status_code=422, detail="Write the academic year like 2025-2026")
    body = await _read_file(file)
    return await _call(IqacService(db).upload(
        access, filename=file.filename or "", content_type=file.content_type, body=body,
        title=title, document_type=document_type, description=description,
        department_id=department_id, academic_year=academic_year, valid_until=valid_until,
        criterion_ids=_uuid_list(criterion_ids),
    ))


@router.get("/evidence/{document_id}", response_model=EvidenceDetail)
async def get_evidence(document_id: UUID, access: _Reader, db: _Db):
    return await _call(IqacService(db).evidence_detail(access, document_id))


@router.patch("/evidence/{document_id}", response_model=EvidenceDetail)
async def update_evidence(document_id: UUID, data: EvidenceUpdate, access: _Reader, db: _Db):
    return await _call(IqacService(db).update(access, document_id, data))


@router.post("/evidence/{document_id}/versions", response_model=EvidenceDetail, status_code=201)
async def upload_version(
    document_id: UUID,
    access: _Reader,
    db: _Db,
    file: Annotated[UploadFile, File(description="The new version of the document")],
    note: Annotated[str | None, Form()] = None,
):
    body = await _read_file(file)
    return await _call(IqacService(db).add_version(
        access, document_id, filename=file.filename or "", content_type=file.content_type,
        body=body, note=note,
    ))


@router.get("/evidence/{document_id}/download", response_model=DownloadLink)
async def download_evidence(
    document_id: UUID, access: _Reader, db: _Db, version_id: UUID | None = None
):
    return await _call(IqacService(db).download_link(access, document_id, version_id))


@router.put("/evidence/{document_id}/criteria", response_model=EvidenceDetail)
async def set_evidence_criteria(
    document_id: UUID, data: EvidenceLinksUpdate, access: _Reader, db: _Db
):
    """Replace the criteria this document is evidence for."""
    return await _call(IqacService(db).set_links(access, document_id, data.criterion_ids))


@router.post("/evidence/{document_id}/verify", response_model=EvidenceDetail)
async def verify_evidence(document_id: UUID, data: EvidenceVerify, access: _Reader, db: _Db):
    return await _call(IqacService(db).verify(access, document_id, data.note))


@router.post("/evidence/{document_id}/reject", response_model=EvidenceDetail)
async def reject_evidence(document_id: UUID, data: EvidenceReject, access: _Reader, db: _Db):
    return await _call(IqacService(db).reject(access, document_id, data.reason))


@router.delete("/evidence/{document_id}", status_code=204)
async def archive_evidence(document_id: UUID, access: _Reader, db: _Db):
    """Archive a document: it leaves the repository and stops counting as evidence."""
    await _call(IqacService(db).archive(access, document_id))



# ── Work plan ─────────────────────────────────────────────────────────────────

_ActivityStatus = Annotated[str | None, Query(pattern="^(PLANNED|IN_PROGRESS|DONE|CANCELLED)$")]


@router.get("/people", response_model=list[Person])
async def iqac_people(access: _Reader, db: _Db):
    """Staff with IQAC access: who can own a work-plan activity."""
    return await WorkPlanService(db).people(access)


@router.get("/plans", response_model=list[PlanSummary])
async def list_plans(access: _Reader, db: _Db):
    return await WorkPlanService(db).list_plans(access)


@router.post("/plans", response_model=PlanDetail, status_code=201)
async def create_plan(data: PlanCreate, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).create_plan(access, data))


@router.get("/plans/{plan_id}", response_model=PlanDetail)
async def get_plan(
    plan_id: UUID,
    access: _Reader,
    db: _Db,
    activity_status: Annotated[_ActivityStatus, Query(alias="status")] = None,
    department_id: UUID | None = None,
    mine: bool = False,
    overdue: bool = False,
):
    """The plan with its activities; the counts always cover the whole plan."""
    return await _call(WorkPlanService(db).plan_detail(
        access, plan_id, status=activity_status, department_id=department_id, mine=mine,
        overdue=overdue,
    ))


@router.patch("/plans/{plan_id}", response_model=PlanDetail)
async def update_plan(plan_id: UUID, data: PlanUpdate, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).update_plan(access, plan_id, data))


@router.post("/plans/{plan_id}/approve", response_model=PlanDetail)
async def approve_plan(plan_id: UUID, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).approve_plan(access, plan_id))


@router.post("/plans/{plan_id}/close", response_model=PlanDetail)
async def close_plan(plan_id: UUID, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).close_plan(access, plan_id))


@router.post("/plans/{plan_id}/activities", response_model=ActivityDetail, status_code=201)
async def add_activity(plan_id: UUID, data: ActivityCreate, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).add_activity(access, plan_id, data))


@router.post("/plans/{plan_id}/suggest", response_model=SuggestResult)
async def suggest_activities(plan_id: UUID, data: SuggestFromGaps, access: _Reader, db: _Db):
    """Add an activity for every criterion that isn't met and that the plan doesn't address."""
    async def run():
        detail = await IqacService(db).framework_detail(access, data.framework_id)
        gap_ids = {
            c.id: c.coverage
            for s in detail.standard_list for c in s.criteria
            if c.coverage in ("MISSING", "EXPIRED", "PARTIAL")
        }
        criteria = []
        if gap_ids:
            rows = (await db.scalars(
                select(QualityCriterion).where(QualityCriterion.id.in_(gap_ids))
            )).all()
            order = {cid: i for i, cid in enumerate(gap_ids)}
            criteria = [(c, gap_ids[c.id]) for c in sorted(rows, key=lambda c: order[c.id])]
        return await WorkPlanService(db).suggest_from_gaps(
            access, plan_id, data.framework_id, data.due_date, criteria
        )

    return await _call(run())


@router.get("/activities/{activity_id}", response_model=ActivityDetail)
async def get_activity(activity_id: UUID, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).activity_detail(access, activity_id))


@router.patch("/activities/{activity_id}", response_model=ActivityDetail)
async def update_activity(activity_id: UUID, data: ActivityUpdate, access: _Reader, db: _Db):
    return await _call(WorkPlanService(db).update_activity(access, activity_id, data))


@router.delete("/activities/{activity_id}", status_code=204)
async def delete_activity(activity_id: UUID, access: _Reader, db: _Db):
    await _call(WorkPlanService(db).delete_activity(access, activity_id))


@router.post("/activities/{activity_id}/progress", response_model=ActivityDetail)
async def report_progress(activity_id: UUID, data: ActivityProgress, access: _Reader, db: _Db):
    return await _call(
        WorkPlanService(db).report_progress(access, activity_id, data.status, data.note)
    )


@router.put("/activities/{activity_id}/evidence", response_model=ActivityDetail)
async def set_activity_evidence(
    activity_id: UUID, data: ActivityEvidenceUpdate, access: _Reader, db: _Db
):
    """Replace the evidence documents attached to an activity as proof of the work."""
    return await _call(WorkPlanService(db).set_evidence(access, activity_id, data.document_ids))


@router.get("/criteria/{criterion_id}/activities", response_model=list[ActivityResponse])
async def criterion_activities(criterion_id: UUID, access: _Reader, db: _Db):
    """Work-plan activities (of plans not closed) that serve a criterion."""
    return await WorkPlanService(db).activities_for_criterion(access, criterion_id)


# ── CQI register ──────────────────────────────────────────────────────────────

_CqiStatus = Annotated[
    str | None, Query(pattern="^(IDENTIFIED|PLANNED|IMPLEMENTED|CLOSED|DROPPED)$")
]
_CqiSource = Annotated[
    str | None, Query(pattern="^(ATTAINMENT_GAP|MEETING|SURVEY|AUDIT|EXTERNAL_REVIEW|OTHER)$")
]


@router.get("/cqi", response_model=list[CqiItemResponse])
async def list_cqi_items(
    access: _Reader,
    db: _Db,
    item_status: Annotated[_CqiStatus, Query(alias="status")] = None,
    source: _CqiSource = None,
    department_id: UUID | None = None,
    mine: bool = False,
    overdue: bool = False,
    open_only: bool = False,
):
    return await CqiRegisterService(db).list_items(
        access, status=item_status, source=source, department_id=department_id, mine=mine,
        overdue=overdue, open_only=open_only,
    )


@router.get("/cqi/counts", response_model=CqiCounts)
async def cqi_counts(access: _Reader, db: _Db, department_id: UUID | None = None):
    """Register counts, for one department's items when `department_id` is given."""
    return await CqiRegisterService(db).counts(access, department_id)


@router.get("/cqi/gap-candidates", response_model=list[GapCandidate])
async def cqi_gap_candidates(access: _Reader, db: _Db):
    """Program PO attainment gaps that no open register item addresses yet."""
    return await CqiRegisterService(db).gap_candidates(access)


@router.post("/cqi", response_model=CqiItemDetail, status_code=201)
async def raise_cqi_item(data: CqiItemCreate, access: _Reader, db: _Db):
    return await _call(CqiRegisterService(db).raise_item(access, data))


@router.get("/cqi/{item_id}", response_model=CqiItemDetail)
async def get_cqi_item(item_id: UUID, access: _Reader, db: _Db):
    return await _call(CqiRegisterService(db).item_detail(access, item_id))


@router.patch("/cqi/{item_id}", response_model=CqiItemDetail)
async def update_cqi_item(item_id: UUID, data: CqiItemUpdate, access: _Reader, db: _Db):
    return await _call(CqiRegisterService(db).update_item(access, item_id, data))


@router.post("/cqi/{item_id}/plan", response_model=CqiItemDetail)
async def plan_cqi_item(item_id: UUID, data: CqiPlanInput, access: _Reader, db: _Db):
    """Record the root cause and the action (again, after a review found it not effective)."""
    return await _call(CqiRegisterService(db).plan(
        access, item_id, data.root_cause, data.action_plan, data.due_date
    ))


@router.put("/cqi/{item_id}/evidence", response_model=CqiItemDetail)
async def set_cqi_evidence(item_id: UUID, data: CqiEvidenceUpdate, access: _Reader, db: _Db):
    return await _call(CqiRegisterService(db).set_evidence(access, item_id, data.document_ids))


@router.post("/cqi/{item_id}/implemented", response_model=CqiItemDetail)
async def cqi_implemented(item_id: UUID, data: CqiImplemented, access: _Reader, db: _Db):
    return await _call(CqiRegisterService(db).implemented(access, item_id, data.note))


@router.post("/cqi/{item_id}/review", response_model=CqiItemDetail)
async def review_cqi_item(item_id: UUID, data: CqiReview, access: _Reader, db: _Db):
    """Effective: the item closes. Not effective: back to planning for another cycle."""
    return await _call(CqiRegisterService(db).review(access, item_id, data.effective, data.note))


@router.post("/cqi/{item_id}/drop", response_model=CqiItemDetail)
async def drop_cqi_item(item_id: UUID, data: CqiDrop, access: _Reader, db: _Db):
    return await _call(CqiRegisterService(db).drop(access, item_id, data.reason))


# ── Meetings ──────────────────────────────────────────────────────────────────

@router.get("/meetings", response_model=list[MeetingSummary])
async def list_meetings(access: _Reader, db: _Db):
    return await MeetingService(db).list_meetings(access)


@router.post("/meetings", response_model=MeetingDetail, status_code=201)
async def create_meeting(data: MeetingCreate, access: _Reader, db: _Db):
    return await _call(MeetingService(db).create(access, data))


@router.get("/meetings/{meeting_id}", response_model=MeetingDetail)
async def get_meeting(meeting_id: UUID, access: _Reader, db: _Db):
    return await _call(MeetingService(db).detail(access, meeting_id))


@router.patch("/meetings/{meeting_id}", response_model=MeetingDetail)
async def update_meeting(meeting_id: UUID, data: MeetingUpdate, access: _Reader, db: _Db):
    return await _call(MeetingService(db).update(access, meeting_id, data))


@router.post("/meetings/{meeting_id}/decisions", response_model=MeetingDetail, status_code=201)
async def add_meeting_decision(
    meeting_id: UUID, data: CqiItemCreate, access: _Reader, db: _Db
):
    """Record a decision: it becomes an item in the CQI register."""
    return await _call(MeetingService(db).add_decision(access, meeting_id, data))


@router.post("/meetings/{meeting_id}/finalize", response_model=MeetingDetail)
async def finalize_meeting(meeting_id: UUID, data: MeetingFinalize, access: _Reader, db: _Db):
    """Lock the minutes; optionally file them in the evidence vault as a PDF."""
    return await _call(MeetingService(db).finalize(
        access, meeting_id, data.file_as_evidence, data.criterion_ids
    ))


# ── Dashboard and annual report ───────────────────────────────────────────────

@router.get("/dashboard", response_model=IqacDashboard)
async def iqac_dashboard(access: _Reader, db: _Db):
    """The quality score, readiness by standard and what needs attention."""
    return await DashboardService(db).dashboard(access)


@router.get("/reports/annual", response_class=Response)
async def annual_report(
    access: _Reader, db: _Db,
    academic_year: Annotated[str | None, Query(pattern=ACADEMIC_YEAR_PATTERN)] = None,
):
    """The annual quality assurance report for an academic year, as a PDF."""
    if not (access.can_manage_plan or access.can_manage_cqi or access.can_review):
        raise HTTPException(status_code=403, detail="Only the IQAC writes the annual report")
    from app.modules.iqac.dashboard import _today

    year = academic_year or academic_year_of(_today())
    _, body = await DashboardService(db).annual_report(access, year)
    return Response(
        content=body, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="aqar-{year}.pdf"'},
    )


@router.post("/reports/annual/file", response_model=EvidenceDetail, status_code=201)
async def file_annual_report(data: AnnualReportFile, access: _Reader, db: _Db):
    """Generate the annual report and file it in the evidence vault."""
    return await _call(DashboardService(db).file_annual_report(
        access, data.academic_year, data.criterion_ids
    ))


@router.post("/cqi/check-attainment")
async def check_cqi_attainment(access: _Reader, db: _Db):
    """Compare every gap-linked register item with the latest PO attainment now."""
    if not access.can_manage_cqi:
        raise HTTPException(status_code=403, detail="Only the IQAC can do this")
    changed = await check_organization(db, access.org_id)
    await db.commit()
    return {"changed": changed}


# ── Surveys ───────────────────────────────────────────────────────────────────

@router.get("/survey-templates", response_model=list[SurveyTemplate])
async def survey_templates(access: _Reader, db: _Db):
    return SurveyService(db).templates()


@router.get("/surveys", response_model=list[SurveySummary])
async def list_surveys(access: _Reader, db: _Db):
    return await SurveyService(db).list_surveys(access)


@router.post("/surveys", response_model=SurveyDetail, status_code=201)
async def create_survey(data: SurveyCreate, access: _Reader, db: _Db):
    return await _call(SurveyService(db).create(access, data))


@router.get("/surveys/{survey_id}", response_model=SurveyDetail)
async def get_survey(survey_id: UUID, access: _Reader, db: _Db):
    return await _call(SurveyService(db).detail(access, survey_id))


@router.patch("/surveys/{survey_id}", response_model=SurveyDetail)
async def update_survey(survey_id: UUID, data: SurveyUpdate, access: _Reader, db: _Db):
    return await _call(SurveyService(db).update(access, survey_id, data))


@router.delete("/surveys/{survey_id}", status_code=204)
async def delete_survey(survey_id: UUID, access: _Reader, db: _Db):
    await _call(SurveyService(db).delete(access, survey_id))


@router.post("/surveys/{survey_id}/open", response_model=SurveyDetail)
async def open_survey(survey_id: UUID, access: _Reader, db: _Db):
    return await _call(SurveyService(db).open(access, survey_id))


@router.post("/surveys/{survey_id}/close", response_model=SurveyDetail)
async def close_survey(survey_id: UUID, access: _Reader, db: _Db):
    return await _call(SurveyService(db).close(access, survey_id))


@router.get("/surveys/{survey_id}/results", response_model=SurveyResults)
async def survey_results(survey_id: UUID, access: _Reader, db: _Db):
    return await _call(SurveyService(db).results(access, survey_id))


@router.post("/surveys/{survey_id}/file", response_model=EvidenceDetail, status_code=201)
async def file_survey_results(survey_id: UUID, data: SurveyFile, access: _Reader, db: _Db):
    """File the results in the evidence vault as a PDF."""
    return await _call(SurveyService(db).file_results(access, survey_id, data.criterion_ids))


# Answered by anyone with the link: no login. Nothing identifying is stored.
public_router = APIRouter(prefix="/public/surveys", tags=["IQAC public surveys"])


@public_router.get("/{token}", response_model=PublicSurvey)
async def public_survey(token: str, db: _Db):
    return await _call(SurveyService(db).public(token[:40]))


@public_router.post("/{token}/responses", status_code=201)
async def submit_survey(token: str, data: PublicSubmission, request: Request, db: _Db):
    address = request.headers.get("x-real-ip") or (
        request.client.host if request.client else None
    )
    await _call(SurveyService(db).submit(token[:40], data, address))
    return {"ok": True}
