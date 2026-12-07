from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_permission
from app.modules.cqi.exceptions import (
    GapNotFoundError,
    GapNotReopenableError,
    GapNotWaivableError,
)
from app.modules.cqi.schemas import (
    COAttainmentGapResponse,
    CQIFilters,
    CQISummary,
    GapWaiveRequest,
    POAttainmentGapResponse,
    POGapSection,
)
from app.modules.cqi.scope import GapScope, scope_for
from app.modules.cqi.service import CQIGapService
from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse

router = APIRouter(prefix="/cqi", tags=["CQI"])

_view = require_permission("cqi.read")
_waive = require_permission("cqi.gap.waive")

_GapStatus = Annotated[
    str | None,
    Query(pattern="^(OPEN|ADDRESSED|CLOSED|WAIVED)$", description="Filter by gap status"),
]


def _viewer_scope(
    manifest: Annotated[PermissionManifestResponse, Depends(_view)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> GapScope:
    return scope_for(current_user, manifest)


def _waiver_scope(
    manifest: Annotated[PermissionManifestResponse, Depends(_waive)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> GapScope:
    return scope_for(current_user, manifest)


_Viewer = Annotated[GapScope, Depends(_viewer_scope)]
_Waiver = Annotated[GapScope, Depends(_waiver_scope)]
_Db = Annotated[AsyncSession, Depends(get_db)]


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, GapNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


# ── Filters ───────────────────────────────────────────────────────────────────

@router.get("/filters", response_model=CQIFilters)
async def get_cqi_filters(scope: _Viewer, db: _Db):
    """Programs and terms that have gaps this user may see."""
    return await CQIGapService(db).filters(scope)


# ── Gap lists ─────────────────────────────────────────────────────────────────

@router.get("/gaps/co", response_model=list[COAttainmentGapResponse])
async def list_co_gaps(
    scope: _Viewer,
    db: _Db,
    program_id: UUID | None = None,
    academic_term_id: UUID | None = None,
    gap_status: _GapStatus = None,
):
    return await CQIGapService(db).list_co_gaps(scope, program_id, academic_term_id, gap_status)


@router.get(
    "/section-offerings/{so_id}/gaps",
    response_model=list[COAttainmentGapResponse],
)
async def list_gaps_for_offering(so_id: UUID, scope: _Viewer, db: _Db):
    return await CQIGapService(db).list_co_gaps_for_offering(scope, so_id)


@router.get("/gaps/po", response_model=list[POAttainmentGapResponse])
async def list_po_gaps(
    scope: _Viewer,
    db: _Db,
    program_id: UUID | None = None,
    academic_term_id: UUID | None = None,
    gap_status: _GapStatus = None,
):
    return await CQIGapService(db).list_po_gaps(scope, program_id, academic_term_id, gap_status)


@router.get("/gaps/po/{gap_id}/sections", response_model=list[POGapSection])
async def list_po_gap_sections(gap_id: UUID, scope: _Viewer, db: _Db):
    """The sections behind a PO gap: each one's attainment of that PO, weakest first."""
    try:
        return await CQIGapService(db).po_gap_sections(scope, gap_id)
    except GapNotFoundError as exc:
        raise _http(exc)


# ── Summary ───────────────────────────────────────────────────────────────────

@router.get("/summary", response_model=CQISummary)
async def get_cqi_summary(
    scope: _Viewer,
    db: _Db,
    program_id: UUID | None = None,
    academic_term_id: UUID | None = None,
):
    return await CQIGapService(db).get_summary(scope, program_id, academic_term_id)


# ── Waivers ───────────────────────────────────────────────────────────────────

@router.post("/gaps/co/{gap_id}/waive", response_model=COAttainmentGapResponse)
async def waive_co_gap(
    gap_id: UUID,
    body: GapWaiveRequest,
    scope: _Waiver,
    current_user: Annotated[User, Depends(get_current_user)],
    db: _Db,
):
    try:
        return await CQIGapService(db).waive_co_gap(scope, gap_id, current_user.id, body.reason)
    except (GapNotFoundError, GapNotWaivableError) as exc:
        raise _http(exc)


@router.post("/gaps/po/{gap_id}/waive", response_model=POAttainmentGapResponse)
async def waive_po_gap(
    gap_id: UUID,
    body: GapWaiveRequest,
    scope: _Waiver,
    current_user: Annotated[User, Depends(get_current_user)],
    db: _Db,
):
    try:
        return await CQIGapService(db).waive_po_gap(scope, gap_id, current_user.id, body.reason)
    except (GapNotFoundError, GapNotWaivableError) as exc:
        raise _http(exc)


@router.post("/gaps/co/{gap_id}/reopen", response_model=COAttainmentGapResponse)
async def reopen_co_gap(
    gap_id: UUID,
    scope: _Waiver,
    current_user: Annotated[User, Depends(get_current_user)],
    db: _Db,
):
    """Undo a waiver: the gap is open again until attainment shows the CO met."""
    try:
        return await CQIGapService(db).reopen_co_gap(scope, gap_id, current_user.id)
    except (GapNotFoundError, GapNotReopenableError) as exc:
        raise _http(exc)


@router.post("/gaps/po/{gap_id}/reopen", response_model=POAttainmentGapResponse)
async def reopen_po_gap(
    gap_id: UUID,
    scope: _Waiver,
    current_user: Annotated[User, Depends(get_current_user)],
    db: _Db,
):
    """Undo a waiver: the gap is open again until attainment shows the PO met."""
    try:
        return await CQIGapService(db).reopen_po_gap(scope, gap_id, current_user.id)
    except (GapNotFoundError, GapNotReopenableError) as exc:
        raise _http(exc)
