import re
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_any_permission, require_permission
from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse
from app.modules.iqac.access import MANAGE, READ, UPLOAD, VERIFY, IqacAccess, access_for
from app.modules.iqac.exceptions import IqacError
from app.modules.iqac.schemas import (
    ACADEMIC_YEAR_PATTERN,
    CriterionCreate,
    CriterionUpdate,
    DepartmentOption,
    DownloadLink,
    EvidenceCounts,
    EvidenceDetail,
    EvidenceLinksUpdate,
    EvidenceReject,
    EvidenceResponse,
    EvidenceUpdate,
    EvidenceVerify,
    FrameworkCreate,
    FrameworkDetail,
    FrameworkSummary,
    FrameworkUpdate,
    IqacMe,
    StandardCreate,
    StandardUpdate,
)
from app.modules.iqac.service import MAX_FILE_BYTES, IqacService

router = APIRouter(prefix="/iqac", tags=["IQAC"])

# Anyone who works with IQAC evidence may read it; the gate for reading is any IQAC code.
_read_gate = require_any_permission(READ, UPLOAD, VERIFY, MANAGE)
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
    )


@router.get("/departments", response_model=list[DepartmentOption])
async def iqac_departments(access: _Reader, db: _Db):
    """The organization's active departments, for filing and filtering evidence."""
    return await IqacService(db).departments(access)


# ── Frameworks ────────────────────────────────────────────────────────────────

@router.get("/frameworks", response_model=list[FrameworkSummary])
async def list_frameworks(access: _Reader, db: _Db, department_id: UUID | None = None):
    return await IqacService(db).list_frameworks(access, department_id)


@router.post("/frameworks/bac", response_model=FrameworkDetail, status_code=201)
async def install_bac(access: _Manager, db: _Db):
    """Install the BAC standards and criteria for this organization (once)."""
    return await _call(IqacService(db).install_bac(access))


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
async def evidence_counts(access: _Reader, db: _Db):
    return await IqacService(db).counts(access)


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

