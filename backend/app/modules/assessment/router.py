from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_any_permission, require_permission
from app.modules.iam.models import User
from app.modules.iam.schemas import PermissionManifestResponse
from app.modules.assessment.schemas import (
    AssessmentCOWeightCreate,
    AssessmentCOWeightResponse,
    BulkApproveMLRequest,
    BulkApproveMLResponse,
    AssessmentCreate,
    AssessmentResponse,
    AssessmentUpdate,
    BulkApprovePCRequest,
    BulkApprovePCResponse,
    CombinedEndReportPdfRequest,
    CourseEndReportResponse,
    CourseEndReportSubmit,
    PublicStudentResults,
    StudentCourseEnrollment,
    StudentCurriculum,
    StudentResultsBundle,
    EnrollmentBulkCreate,
    EnrollmentBulkResponse,
    EnrollmentCreate,
    EnrollmentResponse,
    EnrollmentWithStudentResponse,
    FydpCourse,
    FydpImportPreview,
    FydpImportResult,
    FydpImportTerm,
    MarkCreate,
    MarkResponse,
    MarkUpdate,
    MarksheetAttainmentResponse,
    MarksheetCellUpdate,
    MarksheetGridResponse,
    MarksheetMarkResponse,
    MarksheetQuestionResponse,
    MarksheetQuestionsUpdate,
    MLRejectRequest,
    ResultPublicationResponse,
    ResultSubmissionListItem,
    StudentBulkImportRequest,
    StudentBulkImportResponse,
    StudentCreate,
    StudentResponse,
    StudentUpdate,
)
from app.modules.assessment.exceptions import (
    FydpImportFileTooLargeError,
    MarksheetModuleLeaderScopeError,
)
from app.modules.assessment.fydp_import_service import (
    MAX_UPLOAD_BYTES,
    ConfigureScope,
    FydpMarksImportService,
)
from app.modules.assessment.models import Student
from app.modules.assessment.student_portal import student_courses, student_curriculum
from app.modules.workforce.schemas import StudentSkillsResponse
from app.modules.workforce.service import skills_for_student
from app.modules.assessment.service import (
    AssessmentService,
    CourseEndReportService,
    EnrollmentService,
    MarksheetService,
    MarksService,
    ResultPublicationService,
    StudentService,
    build_drive_links_workbook,
    render_end_report_pdf,
    render_student_po_report_pdf,
    render_marksheet_course_report_pdf,
    render_marksheet_report_pdf,
)
from app.modules.curriculum.models import SectionOffering
from app.modules.curriculum.repository import ModuleLeaderAssignmentRepository

router = APIRouter(tags=["Assessment"])


def _marksheet_scoped_user_id(manifest: PermissionManifestResponse, current_user: User) -> UUID | None:
    """
    Returns None for users with org-wide assessment configuration rights (PC/SA),
    or the acting user's id for section teachers, who are restricted to sections they teach.
    """
    if manifest.is_super_admin or "assessment.configure" in manifest.permissions:
        return None
    return current_user.id


def _result_scoped_user_id(manifest: PermissionManifestResponse, current_user: User) -> UUID | None:
    """
    Returns None for users with org-wide result review rights (PC/SA),
    or the acting user's id for Module Leaders, who are restricted to courses they lead.
    """
    if manifest.is_super_admin or "result.approve.pc" in manifest.permissions or "result.publish" in manifest.permissions:
        return None
    return current_user.id


def _result_program_scope(manifest: PermissionManifestResponse) -> list[UUID] | None:
    """
    Programs a Program Coordinator is restricted to, based on their PROGRAM-scoped
    role assignment(s). Returns None (no restriction) for super admins and for
    users whose result-review permission was granted at GLOBAL scope.
    """
    if manifest.is_super_admin or not manifest.program_ids:
        return None
    return manifest.program_ids


# ── Public result lookup (no authentication) ──────────────────────────────────

@router.get("/public/student-results", response_model=PublicStudentResults)
async def public_student_results(
    uid: Annotated[str, Query(description="Student ID number")],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Public lookup of a student's published CO/PO attainment by their student ID
    number. No authentication required."""
    svc = MarksheetService(db)
    data = await svc.get_public_results_by_uid(uid.strip())
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student found with that ID. Please check and try again.",
        )
    return data


@router.get("/public/student-results/pdf")
async def public_student_results_pdf(
    uid: Annotated[str, Query(description="Student ID number")],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Public download of a formal Program Outcome Attainment Report PDF, looked up
    by student ID number. No authentication required."""
    svc = MarksheetService(db)
    context = await svc.build_student_po_report_context_by_uid(uid.strip())
    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student found with that ID. Please check and try again.",
        )
    pdf_bytes = await render_student_po_report_pdf(context)
    filename = f"{context['student']['student_id_number']}_PO_Attainment_Report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _public_student(uid: str, db: AsyncSession) -> Student:
    student = await MarksheetService(db).find_student_by_uid(uid.strip())
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student found with that ID. Please check and try again.",
        )
    return student


@router.get("/public/student-courses", response_model=list[StudentCourseEnrollment])
async def public_student_courses(
    uid: Annotated[str, Query(description="Student ID number")],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """The courses a student is enrolled in, looked up by student ID. No authentication:
    the same page a signed-in student sees under My Courses."""
    return await student_courses(db, await _public_student(uid, db))


@router.get("/public/student-curriculum", response_model=StudentCurriculum | None)
async def public_student_curriculum(
    uid: Annotated[str, Query(description="Student ID number")],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """The curriculum of a student's batch, looked up by student ID. No authentication."""
    return await student_curriculum(db, await _public_student(uid, db))


@router.get("/public/student-skills", response_model=StudentSkillsResponse)
async def public_student_skills(
    uid: Annotated[str, Query(description="Student ID number")],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """A student's published results set against the skills employers ask for, looked up
    by student ID. No authentication; computed in code, no model is called."""
    return await skills_for_student(db, await _public_student(uid, db))


# ── Students ──────────────────────────────────────────────────────────────────

async def _linked_student(user: User, db: AsyncSession) -> Student | None:
    if user.linked_student_id is None:
        return None
    return await db.scalar(select(Student).where(
        Student.id == user.linked_student_id, Student.organization_id == user.organization_id,
    ))


@router.get("/students/me/courses", response_model=list[StudentCourseEnrollment])
async def get_my_courses(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """The signed-in student's enrolled courses, newest term first."""
    student = await _linked_student(current_user, db)
    return await student_courses(db, student) if student else []


@router.get("/students/me/curriculum", response_model=StudentCurriculum | None)
async def get_my_curriculum(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """The curriculum of the signed-in student's batch."""
    student = await _linked_student(current_user, db)
    return await student_curriculum(db, student) if student else None


@router.get("/students/me/results", response_model=StudentResultsBundle)
async def get_my_results(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Published CO/PO attainment results for the logged-in student, plus the full
    active program-outcome list. Returns an empty bundle if the user is not linked
    to a student record."""
    if current_user.linked_student_id is None:
        return StudentResultsBundle()
    svc = MarksheetService(db)
    return await svc.get_results_bundle_for_student(
        current_user.linked_student_id, current_user.organization_id
    )


@router.get("/students/me/results/pdf")
async def get_my_results_pdf(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Download a formal Program Outcome Attainment Report PDF for the logged-in
    student."""
    if current_user.linked_student_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student record is linked to this account.",
        )
    svc = MarksheetService(db)
    context = await svc.build_student_po_report_context(
        current_user.linked_student_id, current_user.organization_id
    )
    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student record is linked to this account.",
        )
    pdf_bytes = await render_student_po_report_pdf(context)
    filename = f"{context['student']['student_id_number']}_PO_Attainment_Report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/students", response_model=list[StudentResponse])
async def list_students(
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    program_id: UUID | None = None,
    batch_id: UUID | None = None,
    search: str | None = None,
):
    svc = StudentService(db)
    return await svc.list_active(current_user.organization_id, program_id, batch_id, search)


@router.post("/students", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
async def create_student(
    body: StudentCreate,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.configure", "enrollment.manage_own"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = StudentService(db)
    return await svc.create(body, current_user.organization_id)


@router.post("/students/bulk-import", response_model=StudentBulkImportResponse)
async def bulk_import_students(
    body: StudentBulkImportRequest,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.configure", "enrollment.manage_own"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = StudentService(db)
    return await svc.bulk_import(body.students, current_user.organization_id)


@router.get("/students/{student_id}", response_model=StudentResponse)
async def get_student(
    student_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = StudentService(db)
    return await svc.get(student_id, current_user.organization_id)


@router.patch("/students/{student_id}", response_model=StudentResponse)
async def update_student(
    student_id: UUID,
    body: StudentUpdate,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = StudentService(db)
    return await svc.update(student_id, body, current_user.organization_id)


@router.delete("/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_student(
    student_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = StudentService(db)
    await svc.delete(student_id, current_user.organization_id)


# ── Enrollments ───────────────────────────────────────────────────────────────

@router.get("/enrollments", response_model=list[EnrollmentResponse])
async def list_enrollments(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = EnrollmentService(db)
    return await svc.list_by_offering(section_offering_id, current_user.organization_id)


@router.get("/enrollments/roster", response_model=list[EnrollmentWithStudentResponse])
async def get_enrollment_roster(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.read", "marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = EnrollmentService(db)
    rows = await svc.list_roster(section_offering_id, current_user.organization_id)
    return [
        EnrollmentWithStudentResponse(
            id=enrollment.id,
            student_id=student.id,
            student_id_number=student.student_id_number,
            full_name=student.full_name,
            email=student.email,
            status=enrollment.status,
            enrolled_at=enrollment.enrolled_at,
        )
        for enrollment, student in rows
    ]


@router.post("/enrollments", response_model=EnrollmentResponse, status_code=status.HTTP_201_CREATED)
async def create_enrollment(
    body: EnrollmentCreate,
    manifest: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.configure", "enrollment.manage_own"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = EnrollmentService(db)
    return await svc.enroll(
        body, current_user.organization_id, acting_user_id=_marksheet_scoped_user_id(manifest, current_user)
    )


@router.post("/enrollments/bulk", response_model=EnrollmentBulkResponse, status_code=status.HTTP_201_CREATED)
async def bulk_enroll(
    body: EnrollmentBulkCreate,
    manifest: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.configure", "enrollment.manage_own"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = EnrollmentService(db)
    return await svc.bulk_enroll(
        body, current_user.organization_id, acting_user_id=_marksheet_scoped_user_id(manifest, current_user)
    )


@router.delete("/enrollments/{enrollment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unenroll_student(
    enrollment_id: UUID,
    manifest: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.configure", "enrollment.manage_own"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = EnrollmentService(db)
    await svc.unenroll(
        enrollment_id, current_user.organization_id, acting_user_id=_marksheet_scoped_user_id(manifest, current_user)
    )


# ── Assessments ───────────────────────────────────────────────────────────────

@router.get("/assessments", response_model=list[AssessmentResponse])
async def list_assessments(
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    section_offering_id: UUID | None = None,
):
    svc = AssessmentService(db)
    if section_offering_id is not None:
        return await svc.list_by_offering(section_offering_id, current_user.organization_id)
    return await svc.list_all(current_user.organization_id)


@router.post("/assessments", response_model=AssessmentResponse, status_code=status.HTTP_201_CREATED)
async def create_assessment(
    body: AssessmentCreate,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    return await svc.create(body, current_user.organization_id)


@router.get("/assessments/{assessment_id}", response_model=AssessmentResponse)
async def get_assessment(
    assessment_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    return await svc.get(assessment_id, current_user.organization_id)


@router.patch("/assessments/{assessment_id}", response_model=AssessmentResponse)
async def update_assessment(
    assessment_id: UUID,
    body: AssessmentUpdate,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    return await svc.update(assessment_id, body, current_user.organization_id)


@router.post("/assessments/{assessment_id}/open-marks", response_model=AssessmentResponse)
async def open_marks(
    assessment_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.publish_config"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    return await svc.open_marks(assessment_id, current_user.organization_id)


@router.get("/assessments/{assessment_id}/co-weights", response_model=list[AssessmentCOWeightResponse])
async def list_co_weights(
    assessment_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    return await svc.list_co_weights(assessment_id, current_user.organization_id)


@router.post(
    "/assessments/{assessment_id}/co-weights",
    response_model=AssessmentCOWeightResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_co_weight(
    assessment_id: UUID,
    body: AssessmentCOWeightCreate,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    return await svc.add_co_weight(assessment_id, body, current_user.organization_id)


@router.delete(
    "/assessments/{assessment_id}/co-weights/{weight_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_co_weight(
    assessment_id: UUID,
    weight_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = AssessmentService(db)
    await svc.remove_co_weight(assessment_id, weight_id, current_user.organization_id)


# ── Marks ─────────────────────────────────────────────────────────────────────

@router.get("/marks", response_model=list[MarkResponse])
async def list_marks(
    assessment_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksService(db)
    return await svc.list_by_assessment(assessment_id, current_user.organization_id)


@router.post("/marks", response_model=MarkResponse, status_code=status.HTTP_201_CREATED)
async def enter_mark(
    body: MarkCreate,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("marks.enter"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksService(db)
    return await svc.enter_mark(body, current_user.organization_id, current_user.id)


@router.get("/marks/{mark_id}", response_model=MarkResponse)
async def get_mark(
    mark_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksService(db)
    return await svc.get_mark(mark_id, current_user.organization_id)


@router.patch("/marks/{mark_id}", response_model=MarkResponse)
async def update_mark(
    mark_id: UUID,
    body: MarkUpdate,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("marks.update"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksService(db)
    return await svc.update_mark(mark_id, body, current_user.organization_id)


# ── Results ───────────────────────────────────────────────────────────────────

@router.get("/results", response_model=list[ResultSubmissionListItem])
async def list_result_submissions(
    manifest: Annotated[
        PermissionManifestResponse,
        Depends(require_any_permission("result.approve.ml", "result.approve.pc", "result.publish")),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    course_id: Annotated[UUID | None, Query()] = None,
    batch_id: Annotated[UUID | None, Query()] = None,
    academic_term_id: Annotated[UUID | None, Query()] = None,
):
    svc = ResultPublicationService(db)
    return await svc.list_submissions(
        current_user.organization_id,
        acting_user_id=_result_scoped_user_id(manifest, current_user),
        status=status_filter,
        course_id=course_id,
        batch_id=batch_id,
        academic_term_id=academic_term_id,
        program_ids=_result_program_scope(manifest),
    )


@router.get("/results/courses/{course_id}/drive-links.xlsx")
async def download_course_drive_links(
    course_id: UUID,
    batch_id: Annotated[UUID, Query()],
    academic_term_id: Annotated[UUID, Query()],
    _: Annotated[PermissionManifestResponse, Depends(require_permission("result.approve.pc"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Excel export (for the Program Coordinator) of every submitted section's
    course-end-report Drive link for one course/batch/term, once results have
    been submitted up to them."""
    svc = ResultPublicationService(db)
    rows = await svc.list_submissions(
        current_user.organization_id,
        course_id=course_id,
        batch_id=batch_id,
        academic_term_id=academic_term_id,
    )
    rows = [r for r in rows if r["status"] != "DRAFT"]
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No submitted sections found for this course/batch/term.")

    xlsx_bytes = build_drive_links_workbook(rows)
    course_code = rows[0]["course_code"]
    filename = f"{course_code}_drive_links.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/results/bulk-approve-ml", response_model=BulkApproveMLResponse)
async def bulk_approve_ml(
    body: BulkApproveMLRequest,
    manifest: Annotated[PermissionManifestResponse, Depends(require_permission("result.approve.ml"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    approved_count = await svc.bulk_approve_ml(
        current_user.organization_id,
        body.course_id,
        current_user.id,
        acting_user_id=_result_scoped_user_id(manifest, current_user),
        batch_id=body.batch_id,
        academic_term_id=body.academic_term_id,
    )
    return BulkApproveMLResponse(approved_count=approved_count)


@router.post("/results/bulk-approve-pc", response_model=BulkApprovePCResponse)
async def bulk_approve_pc(
    body: BulkApprovePCRequest,
    manifest: Annotated[PermissionManifestResponse, Depends(require_permission("result.approve.pc"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    published_count = await svc.bulk_approve_pc(
        current_user.organization_id,
        current_user.id,
        course_id=body.course_id,
        batch_id=body.batch_id,
        academic_term_id=body.academic_term_id,
        program_ids=_result_program_scope(manifest),
    )
    return BulkApprovePCResponse(published_count=published_count)


@router.get("/results/{section_offering_id}", response_model=ResultPublicationResponse)
async def get_result_publication(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.read"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    return await svc.get_by_offering(section_offering_id, current_user.organization_id)


@router.post("/results/{section_offering_id}/submit", response_model=ResultPublicationResponse)
async def submit_results(
    section_offering_id: UUID,
    manifest: Annotated[PermissionManifestResponse, Depends(require_permission("result.submit"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    return await svc.submit(
        section_offering_id,
        current_user.organization_id,
        current_user.id,
        acting_user_id=_marksheet_scoped_user_id(manifest, current_user),
    )


@router.post("/results/{section_offering_id}/approve-ml", response_model=ResultPublicationResponse)
async def approve_ml(
    section_offering_id: UUID,
    manifest: Annotated[PermissionManifestResponse, Depends(require_permission("result.approve.ml"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    return await svc.approve_ml(
        section_offering_id,
        current_user.organization_id,
        current_user.id,
        acting_user_id=_result_scoped_user_id(manifest, current_user),
    )


@router.post("/results/{section_offering_id}/reject-ml", response_model=ResultPublicationResponse)
async def reject_ml(
    section_offering_id: UUID,
    body: MLRejectRequest,
    manifest: Annotated[PermissionManifestResponse, Depends(require_permission("result.reject.ml"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    return await svc.reject_ml(
        section_offering_id,
        current_user.organization_id,
        current_user.id,
        body.comment,
        acting_user_id=_result_scoped_user_id(manifest, current_user),
    )


@router.post("/results/{section_offering_id}/approve-pc", response_model=ResultPublicationResponse)
async def approve_pc(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("result.approve.pc"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    return await svc.approve_pc(section_offering_id, current_user.organization_id, current_user.id)


@router.post("/results/{section_offering_id}/publish", response_model=ResultPublicationResponse)
async def publish_results(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("result.publish"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = ResultPublicationService(db)
    return await svc.publish(section_offering_id, current_user.organization_id, current_user.id)


# ── Marksheets ────────────────────────────────────────────────────────────────

@router.get("/marksheets/{section_offering_id}/questions", response_model=list[MarksheetQuestionResponse])
async def list_marksheet_questions(
    section_offering_id: UUID,
    exam_type: Literal["MID", "FINAL"],
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.read", "marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    return await svc.list_questions(section_offering_id, exam_type, current_user.organization_id)


@router.put("/marksheets/{section_offering_id}/questions", response_model=list[MarksheetQuestionResponse])
async def replace_marksheet_questions(
    section_offering_id: UUID,
    exam_type: Literal["MID", "FINAL"],
    body: MarksheetQuestionsUpdate,
    manifest: Annotated[PermissionManifestResponse, Depends(require_permission("assessment.configure"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # MLs (have assessment.configure but not curriculum.create) may only configure
    # questions for courses they are the assigned Module Leader of.
    is_org_admin = manifest.is_super_admin or "curriculum.create" in manifest.permissions
    if not is_org_admin:
        from sqlalchemy import select
        offering = (await db.execute(
            select(SectionOffering).where(SectionOffering.id == section_offering_id)
        )).scalar_one_or_none()
        if offering is not None:
            ml_repo = ModuleLeaderAssignmentRepository(db)
            assignment = await ml_repo.find_active(
                offering.batch_id, offering.academic_term_id, offering.course_id
            )
            if assignment is None or assignment.user_id != current_user.id:
                raise MarksheetModuleLeaderScopeError()

    svc = MarksheetService(db)
    return await svc.replace_questions(
        section_offering_id,
        exam_type,
        current_user.organization_id,
        body.questions,
        acting_user_id=_marksheet_scoped_user_id(manifest, current_user),
    )


@router.get("/marksheets/{section_offering_id}/grid", response_model=MarksheetGridResponse)
async def get_marksheet_grid(
    section_offering_id: UUID,
    exam_type: Literal["MID", "FINAL"],
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.read", "marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    return await svc.get_grid(section_offering_id, exam_type, current_user.organization_id)


@router.patch("/marksheets/{section_offering_id}/marks", response_model=MarksheetMarkResponse)
async def update_marksheet_mark(
    section_offering_id: UUID,
    body: MarksheetCellUpdate,
    manifest: Annotated[PermissionManifestResponse, Depends(require_any_permission("marks.enter", "marks.update"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    return await svc.upsert_mark(
        body,
        current_user.organization_id,
        current_user.id,
        acting_user_id=_marksheet_scoped_user_id(manifest, current_user),
    )


@router.get("/marksheets/{section_offering_id}/attainment", response_model=MarksheetAttainmentResponse)
async def get_marksheet_attainment(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.read", "attainment.read", "marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    return await svc.get_attainment(section_offering_id, current_user.organization_id)


@router.get("/marksheets/{section_offering_id}/grade-distribution")
async def get_grade_distribution(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.read", "attainment.read", "marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    return await svc.get_grade_distribution(section_offering_id, current_user.organization_id)


@router.get("/marksheets/{section_offering_id}/report-pdf")
async def get_marksheet_report_pdf(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("assessment.read", "marks.read.section"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    context = await svc.build_report_context(section_offering_id, current_user.organization_id)
    pdf_bytes = await render_marksheet_report_pdf(context)
    filename = f"{context['section']['course_code']}_{context['section']['section_name']}_section_report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/marksheets/course-report-pdf")
async def get_marksheet_course_report_pdf(
    course_id: UUID,
    batch_id: UUID,
    academic_term_id: UUID,
    _: Annotated[
        PermissionManifestResponse,
        Depends(require_any_permission("assessment.read", "result.approve.ml", "result.approve.pc", "result.publish")),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = MarksheetService(db)
    context = await svc.build_course_report_context(course_id, batch_id, academic_term_id, current_user.organization_id)
    pdf_bytes = await render_marksheet_course_report_pdf(context)
    filename = f"{context['course']['course_code']}_combined_section_report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── Course End Reports ────────────────────────────────────────────────────────

@router.get("/end-reports/pending/list")
async def list_pending_end_reports(
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("result.approve.ml", "result.approve.pc"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    return await svc.list_pending_for_ml(current_user.organization_id)


@router.get("/end-reports/combined")
async def get_combined_end_report_data(
    course_id: UUID,
    batch_id: UUID,
    academic_term_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("result.approve.ml", "result.approve.pc"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    return await svc.get_combined_data(course_id, batch_id, academic_term_id, current_user.organization_id)


@router.post("/end-reports/combined/pdf")
async def download_combined_end_report_pdf(
    body: CombinedEndReportPdfRequest,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("result.approve.ml", "result.approve.pc"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    context = await svc.build_combined_end_report_context(
        body.course_id,
        body.batch_id,
        body.academic_term_id,
        current_user.organization_id,
        body.ml_feedback,
        [j.model_dump() for j in body.unattained_justifications],
    )
    pdf_bytes = await render_end_report_pdf(context)
    course_code = context["section"]["course_code"]
    filename = f"{course_code}_Combined_End_Report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/end-reports/{section_offering_id}", response_model=CourseEndReportResponse)
async def get_end_report(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("result.submit", "result.approve.ml"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    return await svc.get_response(section_offering_id, current_user.organization_id)


@router.post("/end-reports/{section_offering_id}/save-draft", response_model=CourseEndReportResponse)
async def save_end_report_draft(
    section_offering_id: UUID,
    body: CourseEndReportSubmit,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("result.submit"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    await svc.save_draft(section_offering_id, body, current_user.organization_id, current_user.id)
    # The response carries course/section/term details, not just the report row.
    return await svc.get_response(section_offering_id, current_user.organization_id)


@router.post("/end-reports/{section_offering_id}/submit", response_model=CourseEndReportResponse)
async def submit_end_report(
    section_offering_id: UUID,
    body: CourseEndReportSubmit,
    _: Annotated[PermissionManifestResponse, Depends(require_permission("result.submit"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    await svc.submit(section_offering_id, body, current_user.organization_id, current_user.id)
    return await svc.get_response(section_offering_id, current_user.organization_id)


@router.get("/end-reports/{section_offering_id}/pdf")
async def download_end_report_pdf(
    section_offering_id: UUID,
    _: Annotated[PermissionManifestResponse, Depends(require_any_permission("result.submit", "result.approve.ml"))],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = CourseEndReportService(db)
    context = await svc.build_end_report_context(section_offering_id, current_user.organization_id)
    pdf_bytes = await render_end_report_pdf(context)
    course_code = context["section"]["course_code"]
    section_name = context["section"]["section_name"]
    filename = f"{course_code}_Section_{section_name}_End_Report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── FYDP marks upload ─────────────────────────────────────────────────────────
# One spreadsheet of final marks per CO for an FYDP course, kept on another platform.
# Coordinators and the FYDP Committee upload for every section of the course; section
# teachers for their own.

_FYDP_UPLOAD = "fydp.marks.upload"
_fydp_marks = require_any_permission("marks.enter", "marks.update", _FYDP_UPLOAD)


def _fydp_scoped_user_id(manifest: PermissionManifestResponse, current_user: User) -> UUID | None:
    """None for whole-course uploaders (FYDP Committee, coordinators); else the section teacher."""
    if _FYDP_UPLOAD in manifest.permissions:
        return None
    return _marksheet_scoped_user_id(manifest, current_user)


def _fydp_configure_scope(manifest: PermissionManifestResponse) -> ConfigureScope:
    """Who may set up the FYDP columns from the file's headers (as in FYDP Marks Configuration)."""
    if (
        manifest.is_super_admin
        or "curriculum.create" in manifest.permissions
        or _FYDP_UPLOAD in manifest.permissions
    ):
        return "all"
    if "assessment.configure" in manifest.permissions:
        return "module_leader"
    return "none"


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise FydpImportFileTooLargeError(MAX_UPLOAD_BYTES // (1024 * 1024))
    return data


@router.get("/fydp-marks/courses", response_model=list[FydpCourse])
async def fydp_marks_courses(
    manifest: Annotated[PermissionManifestResponse, Depends(_fydp_marks)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """The FYDP courses the uploader can upload marks for, with each CO's full marks."""
    svc = FydpMarksImportService(db)
    return await svc.courses(
        current_user.organization_id, _fydp_scoped_user_id(manifest, current_user)
    )


@router.get("/fydp-marks/terms", response_model=list[FydpImportTerm])
async def fydp_marks_terms(
    course_id: UUID,
    manifest: Annotated[PermissionManifestResponse, Depends(_fydp_marks)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    svc = FydpMarksImportService(db)
    return await svc.terms(
        course_id, current_user.organization_id, _fydp_scoped_user_id(manifest, current_user)
    )


@router.get("/fydp-marks/template")
async def fydp_marks_template(
    manifest: Annotated[PermissionManifestResponse, Depends(_fydp_marks)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    course_id: UUID | None = None,
    academic_term_id: UUID | None = None,
    section_offering_id: UUID | None = None,
):
    """An Excel file with the students to mark and one column per CO, saved marks filled in."""
    svc = FydpMarksImportService(db)
    filename, data = await svc.template(
        current_user.organization_id,
        current_user.id,
        _fydp_scoped_user_id(manifest, current_user),
        course_id=course_id,
        term_id=academic_term_id,
        section_offering_id=section_offering_id,
    )
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename.replace(chr(34), "")}"'},
    )


@router.post("/fydp-marks/preview", response_model=FydpImportPreview)
async def fydp_marks_preview(
    file: Annotated[UploadFile, File(description="FYDP marks: Excel (.xlsx) or CSV")],
    manifest: Annotated[PermissionManifestResponse, Depends(_fydp_marks)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    course_id: UUID | None = None,
    academic_term_id: UUID | None = None,
    section_offering_id: UUID | None = None,
):
    """Check a marks file and show what would be saved. Nothing is saved."""
    svc = FydpMarksImportService(db)
    return await svc.preview(
        await _read_upload(file),
        file.filename or "",
        current_user.organization_id,
        current_user.id,
        _fydp_scoped_user_id(manifest, current_user),
        _fydp_configure_scope(manifest),
        course_id=course_id,
        term_id=academic_term_id,
        section_offering_id=section_offering_id,
    )


@router.post("/fydp-marks/import", response_model=FydpImportResult)
async def fydp_marks_import(
    file: Annotated[UploadFile, File(description="FYDP marks: Excel (.xlsx) or CSV")],
    manifest: Annotated[PermissionManifestResponse, Depends(_fydp_marks)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    course_id: UUID | None = None,
    academic_term_id: UUID | None = None,
    section_offering_id: UUID | None = None,
):
    """Check the file again and save its marks: all of them, or none if anything is wrong."""
    svc = FydpMarksImportService(db)
    return await svc.apply(
        await _read_upload(file),
        file.filename or "",
        current_user.organization_id,
        current_user.id,
        _fydp_scoped_user_id(manifest, current_user),
        _fydp_configure_scope(manifest),
        course_id=course_id,
        term_id=academic_term_id,
        section_offering_id=section_offering_id,
    )
