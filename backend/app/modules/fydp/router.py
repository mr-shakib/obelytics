from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import (
    get_current_user,
    get_permission_manifest,
    require_any_permission,
    require_permission,
)
from app.modules.fydp import obe_link
from app.modules.fydp import schemas as s
from app.modules.fydp.exceptions import FYDPError
from app.modules.fydp.service import Actor, FYDPService
from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse

router = APIRouter(prefix="/fydp", tags=["FYDP"])

_staff = require_any_permission("fydp.read", "fydp.manage", "fydp.evaluate")
_manage = require_permission("fydp.manage")
_student = require_permission("student.fydp.own")
_policy_reader = require_any_permission(
    "fydp.read", "fydp.manage", "fydp.evaluate", "student.fydp.own"
)

Manifest = Annotated[PermissionManifestResponse, Depends(get_permission_manifest)]
CurrentUser = Annotated[User, Depends(get_current_user)]
DB = Annotated[AsyncSession, Depends(get_db)]


def _actor(user: User, manifest: PermissionManifestResponse) -> Actor:
    return Actor(
        user_id=user.id,
        org_id=user.organization_id,
        is_super_admin=manifest.is_super_admin,
        permissions=frozenset(manifest.permissions),
        program_ids=None if manifest.is_super_admin or not manifest.program_ids
        else list(manifest.program_ids),
    )


def _fail(exc: FYDPError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


# ── Policy ────────────────────────────────────────────────────────────────────

@router.get(
    "/policy", response_model=s.PolicyResponse, dependencies=[Depends(_policy_reader)]
)
async def get_policy(user: CurrentUser, db: DB):
    """The guidebook in force: marks, thresholds, deliverables, checklists and CO map."""
    return await FYDPService(db).policy_response(user.organization_id)


# ── Groups ────────────────────────────────────────────────────────────────────

@router.get("/groups", response_model=list[s.GroupSummary], dependencies=[Depends(_staff)])
async def list_groups(
    user: CurrentUser,
    manifest: Manifest,
    db: DB,
    program_id: UUID | None = None,
    stage: Annotated[
        str | None,
        Query(pattern="^(PROPOSAL|TITLE_DEFENSE|PHASE_I|PRE_DEFENSE|FINAL_DEFENSE|COMPLETED|WITHDRAWN)$"),
    ] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
):
    return await FYDPService(db).list_groups(_actor(user, manifest), program_id, stage, q)


@router.post(
    "/groups", response_model=s.GroupDetail, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_manage)],
)
async def create_group(body: s.GroupCreate, user: CurrentUser, manifest: Manifest, db: DB):
    svc = FYDPService(db)
    actor = _actor(user, manifest)
    try:
        group = await svc.create_group(actor, body)
        return await svc.get_group(actor, group.id)
    except FYDPError as exc:
        raise _fail(exc)


@router.get("/groups/{group_id}", response_model=s.GroupDetail, dependencies=[Depends(_staff)])
async def get_group(group_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    try:
        return await FYDPService(db).get_group(_actor(user, manifest), group_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.patch(
    "/groups/{group_id}", response_model=s.GroupDetail, dependencies=[Depends(_manage)]
)
async def update_group(
    group_id: UUID, body: s.GroupUpdate, user: CurrentUser, manifest: Manifest, db: DB
):
    svc = FYDPService(db)
    actor = _actor(user, manifest)
    try:
        await svc.update_group(actor, group_id, body)
        return await svc.get_group(actor, group_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.post(
    "/groups/{group_id}/members", response_model=s.GroupDetail, dependencies=[Depends(_manage)]
)
async def add_member(
    group_id: UUID, body: s.MemberAdd, user: CurrentUser, manifest: Manifest, db: DB
):
    svc = FYDPService(db)
    actor = _actor(user, manifest)
    try:
        await svc.add_member(actor, group_id, body.student_id)
        return await svc.get_group(actor, group_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.delete(
    "/groups/{group_id}/members/{student_id}", response_model=s.GroupDetail,
    dependencies=[Depends(_manage)],
)
async def withdraw_member(
    group_id: UUID, student_id: UUID, user: CurrentUser, manifest: Manifest, db: DB
):
    svc = FYDPService(db)
    actor = _actor(user, manifest)
    try:
        await svc.withdraw_member(actor, group_id, student_id)
        return await svc.get_group(actor, group_id)
    except FYDPError as exc:
        raise _fail(exc)


# ── Deliverables, meetings, research outputs ──────────────────────────────────

@router.put(
    "/groups/{group_id}/deliverables", response_model=s.DeliverableResponse,
    dependencies=[Depends(_staff)],
)
async def submit_deliverable(
    group_id: UUID, body: s.DeliverableSubmit, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        row = await FYDPService(db).staff_submit_deliverable(
            _actor(user, manifest), group_id, body
        )
        return s.DeliverableResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


@router.post(
    "/deliverables/{deliverable_id}/review", response_model=s.DeliverableResponse,
    dependencies=[Depends(_staff)],
)
async def review_deliverable(
    deliverable_id: UUID, body: s.DeliverableReview, user: CurrentUser, manifest: Manifest,
    db: DB,
):
    try:
        row = await FYDPService(db).review_deliverable(
            _actor(user, manifest), deliverable_id, body
        )
        return s.DeliverableResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


@router.post(
    "/groups/{group_id}/meetings", response_model=s.MeetingResponse,
    status_code=status.HTTP_201_CREATED, dependencies=[Depends(_staff)],
)
async def add_meeting(
    group_id: UUID, body: s.MeetingCreate, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        row = await FYDPService(db).add_meeting(_actor(user, manifest), group_id, body)
        return s.MeetingResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


@router.delete(
    "/meetings/{meeting_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(_staff)],
)
async def delete_meeting(meeting_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    try:
        await FYDPService(db).delete_meeting(_actor(user, manifest), meeting_id)
    except FYDPError as exc:
        raise _fail(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/groups/{group_id}/research-outputs", response_model=s.ResearchOutputResponse,
    status_code=status.HTTP_201_CREATED, dependencies=[Depends(_staff)],
)
async def add_research_output(
    group_id: UUID, body: s.ResearchOutputCreate, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        row = await FYDPService(db).add_research_output(_actor(user, manifest), group_id, body)
        return s.ResearchOutputResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


@router.delete(
    "/research-outputs/{output_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(_staff)],
)
async def delete_research_output(
    output_id: UUID, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        await FYDPService(db).delete_research_output(_actor(user, manifest), output_id)
    except FYDPError as exc:
        raise _fail(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Attempts ──────────────────────────────────────────────────────────────────

@router.patch(
    "/attempts/{attempt_id}", response_model=s.AttemptResponse, dependencies=[Depends(_manage)]
)
async def update_attempt(
    attempt_id: UUID, body: s.AttemptUpdate, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        row = await FYDPService(db).update_attempt(_actor(user, manifest), attempt_id, body)
        return s.AttemptResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


@router.post(
    "/attempts/{attempt_id}/recommend", response_model=s.AttemptResponse,
    dependencies=[Depends(_staff)],
)
async def recommend(attempt_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    """The supervisor recommends the group to the board (§4.2, §6.2)."""
    try:
        row = await FYDPService(db).recommend(_actor(user, manifest), attempt_id)
        return s.AttemptResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


@router.get(
    "/attempts/{attempt_id}/gate", response_model=s.GateResponse, dependencies=[Depends(_staff)]
)
async def get_gate(attempt_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    """What still stands between the group and passing this checkpoint."""
    try:
        return await FYDPService(db).gate(_actor(user, manifest), attempt_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.post(
    "/attempts/{attempt_id}/decide", response_model=s.DecisionResponse,
    dependencies=[Depends(_manage)],
)
async def decide(
    attempt_id: UUID, body: s.DecisionRequest, user: CurrentUser, manifest: Manifest, db: DB
):
    """Record the board's decision. Approval is refused while the gate has blockers."""
    try:
        return await FYDPService(db).decide(_actor(user, manifest), attempt_id, body)
    except FYDPError as exc:
        raise _fail(exc)


@router.get(
    "/attempts/{attempt_id}/marks", response_model=s.MarksGrid, dependencies=[Depends(_staff)]
)
async def get_marks(attempt_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    try:
        return await FYDPService(db).marks_grid(_actor(user, manifest), attempt_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.put(
    "/attempts/{attempt_id}/marks", response_model=s.MarksGrid, dependencies=[Depends(_staff)]
)
async def put_marks(
    attempt_id: UUID, body: s.MarksUpsert, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        return await FYDPService(db).upsert_marks(_actor(user, manifest), attempt_id, body)
    except FYDPError as exc:
        raise _fail(exc)


@router.get(
    "/attempts/{attempt_id}/readiness", response_model=s.ReadinessResponse | None,
    dependencies=[Depends(_staff)],
)
async def get_readiness(attempt_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    try:
        row = await FYDPService(db).get_readiness(_actor(user, manifest), attempt_id)
    except FYDPError as exc:
        raise _fail(exc)
    return s.ReadinessResponse.model_validate(row) if row else None


@router.put(
    "/attempts/{attempt_id}/readiness", response_model=s.ReadinessResponse,
    dependencies=[Depends(_staff)],
)
async def put_readiness(
    attempt_id: UUID, body: s.ReadinessUpsert, user: CurrentUser, manifest: Manifest, db: DB
):
    """Pre-Defense readiness: checklist, plagiarism % and AI-content % (§3.3, §6.3)."""
    try:
        row = await FYDPService(db).upsert_readiness(_actor(user, manifest), attempt_id, body)
        return s.ReadinessResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)


# ── Boards ────────────────────────────────────────────────────────────────────

@router.get("/boards", response_model=list[s.BoardResponse], dependencies=[Depends(_staff)])
async def list_boards(
    user: CurrentUser,
    manifest: Manifest,
    db: DB,
    program_id: UUID | None = None,
    checkpoint: Annotated[
        str | None, Query(pattern="^(TITLE_DEFENSE|PHASE_I|PRE_DEFENSE|FINAL_DEFENSE)$")
    ] = None,
):
    return await FYDPService(db).list_boards(_actor(user, manifest), program_id, checkpoint)


@router.post(
    "/boards", response_model=s.BoardResponse, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_manage)],
)
async def create_board(body: s.BoardCreate, user: CurrentUser, manifest: Manifest, db: DB):
    try:
        return await FYDPService(db).create_board(_actor(user, manifest), body)
    except FYDPError as exc:
        raise _fail(exc)


@router.get("/boards/{board_id}", response_model=s.BoardResponse, dependencies=[Depends(_staff)])
async def get_board(board_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    try:
        return await FYDPService(db).get_board(_actor(user, manifest), board_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.put(
    "/boards/{board_id}/members", response_model=s.BoardResponse,
    dependencies=[Depends(_manage)],
)
async def replace_board_members(
    board_id: UUID, body: s.BoardMembersReplace, user: CurrentUser, manifest: Manifest, db: DB
):
    try:
        return await FYDPService(db).replace_board_members(
            _actor(user, manifest), board_id, body
        )
    except FYDPError as exc:
        raise _fail(exc)


# ── OBE link ──────────────────────────────────────────────────────────────────

@router.post(
    "/offerings/{offering_id}/compile", response_model=s.CompileReport,
    dependencies=[Depends(_manage)],
)
async def compile_offering(offering_id: UUID, user: CurrentUser, manifest: Manifest, db: DB):
    """Write decided FYDP marks into the course offering, one locked assessment per CO."""
    try:
        return await obe_link.compile_offering(db, _actor(user, manifest), offering_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.post(
    "/apply-outcomes", response_model=s.ApplyOutcomesReport, dependencies=[Depends(_manage)]
)
async def apply_outcomes(
    body: s.ApplyOutcomesRequest, user: CurrentUser, manifest: Manifest, db: DB
):
    """Create the guidebook's COs on the FYDP course and map them to PO, domain, K, EP, EA."""
    try:
        return await obe_link.apply_outcomes(db, _actor(user, manifest), body)
    except FYDPError as exc:
        raise _fail(exc)


# ── Lookups ───────────────────────────────────────────────────────────────────

@router.get(
    "/lookup/staff", response_model=list[s.PersonRef], dependencies=[Depends(_manage)]
)
async def lookup_staff(
    user: CurrentUser, manifest: Manifest, db: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
):
    try:
        return await FYDPService(db).lookup_staff(_actor(user, manifest), q)
    except FYDPError as exc:
        raise _fail(exc)


@router.get(
    "/lookup/students", response_model=list[s.StudentRef], dependencies=[Depends(_manage)]
)
async def lookup_students(
    user: CurrentUser, manifest: Manifest, db: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    program_id: UUID | None = None,
):
    try:
        return await FYDPService(db).lookup_students(_actor(user, manifest), q, program_id)
    except FYDPError as exc:
        raise _fail(exc)


@router.get(
    "/lookup/programs", response_model=list[s.ProgramRef], dependencies=[Depends(_staff)]
)
async def lookup_programs(user: CurrentUser, manifest: Manifest, db: DB):
    return await FYDPService(db).lookup_programs(_actor(user, manifest))


@router.get("/lookup/terms", response_model=list[s.TermRef], dependencies=[Depends(_staff)])
async def lookup_terms(user: CurrentUser, manifest: Manifest, db: DB):
    return await FYDPService(db).lookup_terms(_actor(user, manifest))


@router.get(
    "/lookup/courses", response_model=list[s.FYDPCourseRef], dependencies=[Depends(_manage)]
)
async def lookup_courses(user: CurrentUser, manifest: Manifest, db: DB):
    """Final-year thesis/defense courses with the curricula that carry them."""
    return await FYDPService(db).lookup_courses(_actor(user, manifest))


@router.get(
    "/lookup/offerings", response_model=list[s.FYDPOfferingRef],
    dependencies=[Depends(_manage)],
)
async def lookup_offerings(
    user: CurrentUser, manifest: Manifest, db: DB, academic_term_id: UUID | None = None
):
    """Offerings of final-year thesis/defense courses, for linking a phase's marks."""
    return await FYDPService(db).lookup_offerings(_actor(user, manifest), academic_term_id)


# ── Student self-service ──────────────────────────────────────────────────────

@router.get("/me", response_model=s.GroupDetail | None, dependencies=[Depends(_student)])
async def my_group(user: CurrentUser, db: DB):
    """The logged-in student's FYDP group, or null."""
    return await FYDPService(db).my_group(user.id, user.organization_id)


@router.put(
    "/me/deliverables", response_model=s.DeliverableResponse, dependencies=[Depends(_student)]
)
async def my_deliverable(body: s.DeliverableSubmit, user: CurrentUser, db: DB):
    try:
        row = await FYDPService(db).student_submit_deliverable(
            user.id, user.organization_id, body
        )
        return s.DeliverableResponse.model_validate(row)
    except FYDPError as exc:
        raise _fail(exc)
