from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.org.exceptions import (
    DepartmentArchivedError,
    DepartmentHasDependentDataError,
    DepartmentNotFoundError,
    DepartmentShortNameConflictError,
    FacultyArchivedError,
    FacultyHasDepartmentsError,
    FacultyNotFoundError,
    FacultyShortNameConflictError,
    OrgNotFoundError,
    ProgramAcronymConflictError,
    ProgramArchivedError,
    ProgramHasDependentDataError,
    ProgramNotFoundError,
)
from app.modules.org.models import Department, Faculty, Program
from app.modules.org.repository import DepartmentRepository, OrgRepository, ProgramRepository
from app.modules.org.schemas import (
    DepartmentCreate,
    DepartmentUpdate,
    FacultyCreate,
    FacultyUpdate,
    OrgUpdate,
    ProgramCreate,
    ProgramUpdate,
)


class OrgService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = OrgRepository(session)

    async def get(self, org_id: UUID):
        org = await self._repo.get(org_id)
        if org is None:
            raise OrgNotFoundError()
        return org

    async def update(self, org_id: UUID, body: OrgUpdate):
        org = await self._repo.get(org_id)
        if org is None:
            raise OrgNotFoundError()
        data = body.model_dump(exclude_none=True)
        return await self._repo.update(org, data)


class FacultyService:
    """Faculties group an organization's departments."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active(self, organization_id: UUID) -> list[Faculty]:
        return list((await self._session.scalars(
            select(Faculty)
            .where(Faculty.organization_id == organization_id, Faculty.status == "ACTIVE")
            .order_by(Faculty.order_index, Faculty.name)
        )).all())

    async def department_counts(self, organization_id: UUID) -> dict[UUID, int]:
        rows = await self._session.execute(
            select(Department.faculty_id, func.count(Department.id))
            .where(Department.organization_id == organization_id,
                   Department.status == "ACTIVE", Department.faculty_id.is_not(None))
            .group_by(Department.faculty_id)
        )
        return dict(rows.all())

    async def get(self, faculty_id: UUID, organization_id: UUID) -> Faculty:
        faculty = await self._session.get(Faculty, faculty_id)
        if faculty is None or faculty.organization_id != organization_id:
            raise FacultyNotFoundError()
        return faculty

    async def get_active(self, faculty_id: UUID, organization_id: UUID) -> Faculty:
        faculty = await self.get(faculty_id, organization_id)
        if faculty.status != "ACTIVE":
            raise FacultyArchivedError()
        return faculty

    async def _short_name_free(self, short_name: str, organization_id: UUID) -> None:
        taken = await self._session.scalar(
            select(Faculty.id).where(
                Faculty.organization_id == organization_id, Faculty.status == "ACTIVE",
                func.lower(Faculty.short_name) == short_name.lower(),
            )
        )
        if taken:
            raise FacultyShortNameConflictError()

    async def create(self, body: FacultyCreate, organization_id: UUID) -> Faculty:
        await self._short_name_free(body.short_name, organization_id)
        faculty = Faculty(
            organization_id=organization_id, name=body.name.strip(),
            short_name=body.short_name.strip(), description=body.description,
            order_index=body.order_index,
        )
        self._session.add(faculty)
        await self._session.flush()
        await self._session.refresh(faculty)
        return faculty

    async def update(self, faculty_id: UUID, body: FacultyUpdate, organization_id: UUID) -> Faculty:
        faculty = await self.get_active(faculty_id, organization_id)
        data = body.model_dump(exclude_unset=True)
        short_name = data.get("short_name")
        if short_name and short_name.lower() != faculty.short_name.lower():
            await self._short_name_free(short_name, organization_id)
        for key, value in data.items():
            if value is not None or key == "description":
                setattr(faculty, key, value.strip() if isinstance(value, str) else value)
        await self._session.flush()
        await self._session.refresh(faculty)
        return faculty

    async def archive(self, faculty_id: UUID, organization_id: UUID) -> Faculty:
        faculty = await self.get_active(faculty_id, organization_id)
        count = (await self.department_counts(organization_id)).get(faculty.id, 0)
        if count:
            raise FacultyHasDepartmentsError(count)
        faculty.status = "ARCHIVED"
        faculty.archived_at = datetime.now(timezone.utc)
        await self._session.flush()
        await self._session.refresh(faculty)
        return faculty


class DepartmentService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = DepartmentRepository(session)

    async def list_active(self, organization_id: UUID) -> list[Department]:
        return await self._repo.list_active(organization_id)

    async def get(self, dept_id: UUID, organization_id: UUID) -> Department:
        dept = await self._repo.get_by_id(dept_id, organization_id)
        if dept is None:
            raise DepartmentNotFoundError()
        return dept

    async def create(self, body: DepartmentCreate, organization_id: UUID) -> Department:
        existing = await self._repo.find_by_short_name(body.short_name, organization_id)
        if existing:
            raise DepartmentShortNameConflictError()
        if body.faculty_id is not None:
            await FacultyService(self._session).get_active(body.faculty_id, organization_id)
        dept = Department(
            organization_id=organization_id,
            faculty_id=body.faculty_id,
            name=body.name,
            short_name=body.short_name,
            year_established=body.year_established,
            description=body.description,
            vision=body.vision,
            mission=body.mission,
        )
        return await self._repo.create(dept)

    async def update(
        self, dept_id: UUID, body: DepartmentUpdate, organization_id: UUID
    ) -> Department:
        dept = await self._repo.get_by_id(dept_id, organization_id)
        if dept is None:
            raise DepartmentNotFoundError()
        data = body.model_dump(exclude_none=True)
        if "short_name" in data and data["short_name"] != dept.short_name:
            conflict = await self._repo.find_by_short_name(data["short_name"], organization_id)
            if conflict:
                raise DepartmentShortNameConflictError()
        if "faculty_id" in body.model_fields_set:
            # Explicit null takes the department out of its faculty.
            if body.faculty_id is not None and body.faculty_id != dept.faculty_id:
                await FacultyService(self._session).get_active(body.faculty_id, organization_id)
            dept.faculty_id = body.faculty_id
        return await self._repo.update(dept, data)

    async def archive(self, dept_id: UUID, organization_id: UUID) -> Department:
        dept = await self._repo.get_by_id(dept_id, organization_id)
        if dept is None:
            raise DepartmentNotFoundError()
        if dept.status == "ARCHIVED":
            raise DepartmentArchivedError()
        dept.status = "ARCHIVED"
        dept.archived_at = datetime.now(timezone.utc)
        return await self._repo.update(dept, {})

    async def delete(self, dept_id: UUID, organization_id: UUID) -> None:
        from sqlalchemy import delete as sa_delete, func, select

        from app.modules.iam.models import User
        from app.modules.org.models import DepartmentHeadHistory

        dept = await self._repo.get_by_id(dept_id, organization_id)
        if dept is None:
            raise DepartmentNotFoundError()

        # Anything built on top of the department blocks deletion — the user
        # has to remove or reassign it first (or archive instead).
        blockers: list[str] = []
        programs_count = await self._session.scalar(
            select(func.count()).select_from(Program).where(Program.department_id == dept_id)
        )
        if programs_count:
            blockers.append(f"{programs_count} programs")
        users_count = await self._session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.department_id == dept_id, User.status != "DELETED")
        )
        if users_count:
            blockers.append(f"{users_count} users")
        if blockers:
            raise DepartmentHasDependentDataError(blockers)

        # Head history only describes this department — remove it along with it.
        await self._session.execute(
            sa_delete(DepartmentHeadHistory).where(DepartmentHeadHistory.department_id == dept_id)
        )
        await self._session.delete(dept)
        await self._session.commit()

    async def assign_head(self, dept_id: UUID, user_id: UUID, organization_id: UUID) -> Department:
        dept = await self._repo.get_by_id(dept_id, organization_id)
        if dept is None:
            raise DepartmentNotFoundError()
        today = date.today()
        await self._repo.close_current_head(dept_id, today)
        await self._repo.add_head_history(dept_id, user_id, today)
        return dept


class ProgramService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = ProgramRepository(session)

    async def list_active(
        self, organization_id: UUID, department_id: UUID | None = None
    ) -> list[Program]:
        return await self._repo.list_active(organization_id, department_id)

    async def get(self, program_id: UUID, organization_id: UUID) -> Program:
        program = await self._repo.get_by_id(program_id, organization_id)
        if program is None:
            raise ProgramNotFoundError()
        return program

    async def create(self, body: ProgramCreate, organization_id: UUID) -> Program:
        existing = await self._repo.find_by_acronym(body.acronym, organization_id)
        if existing:
            raise ProgramAcronymConflictError()
        program = Program(
            organization_id=organization_id,
            department_id=body.department_id,
            title=body.title,
            acronym=body.acronym,
            program_type=body.program_type,
            minimum_duration_semesters=body.minimum_duration_semesters,
            total_credits=body.total_credits,
            study_mode=body.study_mode,
            description=body.description,
            po_version_id=body.po_version_id,
            is_engineering=body.is_engineering,
        )
        result = await self._repo.create(program)
        if body.po_version_id:
            await self._seed_pos_from_version(result.id, body.po_version_id, organization_id)
        else:
            await self._seed_pos_from_types(result.id, organization_id)
        return result

    async def _seed_pos_from_version(
        self, program_id: UUID, version_id: UUID, organization_id: UUID
    ) -> None:
        from sqlalchemy import and_, select

        from app.modules.obe.models import ProgramOutcome

        version_pos_result = await self._session.execute(
            select(ProgramOutcome)
            .where(
                and_(
                    ProgramOutcome.po_version_id == version_id,
                    ProgramOutcome.organization_id == organization_id,
                    ProgramOutcome.status == "ACTIVE",
                    ProgramOutcome.program_id.is_(None),
                )
            )
            .order_by(ProgramOutcome.order_index)
        )
        version_pos = list(version_pos_result.scalars().all())

        for i, po in enumerate(version_pos, start=1):
            self._session.add(
                ProgramOutcome(
                    organization_id=organization_id,
                    program_id=program_id,
                    po_version_id=version_id,
                    bloom_domain_id=po.bloom_domain_id,
                    code=po.code,
                    reference=po.reference,
                    statement=po.statement,
                    po_type=po.po_type,
                    order_index=po.order_index,
                )
            )
        if version_pos:
            await self._session.flush()

    async def _seed_pos_from_types(self, program_id: UUID, organization_id: UUID) -> None:
        from sqlalchemy import and_, select

        from app.modules.obe.models import ProgramOutcome
        from app.modules.ref_data.models import POType

        po_types_result = await self._session.execute(
            select(POType)
            .where(and_(POType.organization_id == organization_id, POType.is_active.is_(True)))
            .order_by(POType.created_at)
        )
        po_types = list(po_types_result.scalars().all())

        for i, pt in enumerate(po_types, start=1):
            statement = pt.description or pt.name
            self._session.add(
                ProgramOutcome(
                    organization_id=organization_id,
                    program_id=program_id,
                    code=f"PO{i}",
                    statement=statement,
                    po_type=pt.name,
                    order_index=i - 1,
                )
            )
        if po_types:
            await self._session.flush()

    async def update(self, program_id: UUID, body: ProgramUpdate, organization_id: UUID) -> Program:
        program = await self._repo.get_by_id(program_id, organization_id)
        if program is None:
            raise ProgramNotFoundError()
        data = body.model_dump(exclude_none=True)
        if "acronym" in data and data["acronym"] != program.acronym:
            conflict = await self._repo.find_by_acronym(data["acronym"], organization_id)
            if conflict:
                raise ProgramAcronymConflictError()
        return await self._repo.update(program, data)

    async def archive(self, program_id: UUID, organization_id: UUID) -> Program:
        program = await self._repo.get_by_id(program_id, organization_id)
        if program is None:
            raise ProgramNotFoundError()
        if program.status == "ARCHIVED":
            raise ProgramArchivedError()
        program.status = "ARCHIVED"
        program.archived_at = datetime.now(timezone.utc)
        return await self._repo.update(program, {})

    async def delete(self, program_id: UUID, organization_id: UUID) -> None:
        from sqlalchemy import delete as sa_delete, func, select

        from app.modules.accreditation.models import AccreditationCycle
        from app.modules.assessment.models import Student
        from app.modules.attainment.models import AttainmentConfig
        from app.modules.curriculum.models import Curriculum
        from app.modules.obe.models import ProgramEducationalObjective, ProgramMission, ProgramOutcome
        from app.modules.org.models import ProgramCoordinatorHistory

        program = await self._repo.get_by_id(program_id, organization_id)
        if program is None:
            raise ProgramNotFoundError()

        # Real academic work built on top of this program blocks deletion —
        # the user has to remove or reassign it first (or archive instead).
        blockers: list[str] = []
        curricula_count = await self._session.scalar(
            select(func.count()).select_from(Curriculum).where(Curriculum.program_id == program_id)
        )
        if curricula_count:
            blockers.append(f"{curricula_count} curricula")
        students_count = await self._session.scalar(
            select(func.count()).select_from(Student).where(Student.program_id == program_id)
        )
        if students_count:
            blockers.append(f"{students_count} students")
        cycles_count = await self._session.scalar(
            select(func.count()).select_from(AccreditationCycle).where(AccreditationCycle.program_id == program_id)
        )
        if cycles_count:
            blockers.append(f"{cycles_count} accreditation cycles")
        if blockers:
            raise ProgramHasDependentDataError(blockers)

        # Data that only exists to describe this specific program — safe to
        # remove along with it rather than treating as a hard blocker.
        await self._session.execute(sa_delete(ProgramOutcome).where(ProgramOutcome.program_id == program_id))
        await self._session.execute(sa_delete(ProgramMission).where(ProgramMission.program_id == program_id))
        await self._session.execute(
            sa_delete(ProgramEducationalObjective).where(ProgramEducationalObjective.program_id == program_id)
        )
        await self._session.execute(
            sa_delete(ProgramCoordinatorHistory).where(ProgramCoordinatorHistory.program_id == program_id)
        )
        await self._session.execute(sa_delete(AttainmentConfig).where(AttainmentConfig.program_id == program_id))

        await self._session.delete(program)
        await self._session.commit()

    async def assign_coordinator(
        self, program_id: UUID, user_id: UUID, organization_id: UUID, assigned_by: UUID
    ) -> Program:
        from sqlalchemy import and_, select

        from app.modules.iam.models import UserRoleAssignment
        from app.modules.iam.repository.role_repository import RoleRepository
        from app.modules.iam.service.user_service import UserService
        from app.modules.org.models import ProgramCoordinatorHistory

        program = await self._repo.get_by_id(program_id, organization_id)
        if program is None:
            raise ProgramNotFoundError()

        previous_result = await self._session.execute(
            select(ProgramCoordinatorHistory.user_id).where(
                and_(
                    ProgramCoordinatorHistory.program_id == program_id,
                    ProgramCoordinatorHistory.effective_to.is_(None),
                )
            )
        )
        previous_user_id = previous_result.scalar_one_or_none()

        today = date.today()
        await self._repo.close_current_coordinator(program_id, today)
        await self._repo.add_coordinator_history(program_id, user_id, today)

        # The history record is just an audit trail — actually granting (and,
        # on replacement, revoking) the Program Coordinator role at PROGRAM
        # scope is what gives the assignee real access to the program.
        role_repo = RoleRepository(self._session)
        pc_role = await role_repo.find_by_name("Program Coordinator", organization_id)
        if pc_role is not None:
            if previous_user_id is not None and previous_user_id != user_id:
                revoke_result = await self._session.execute(
                    select(UserRoleAssignment).where(
                        and_(
                            UserRoleAssignment.user_id == previous_user_id,
                            UserRoleAssignment.role_id == pc_role.id,
                            UserRoleAssignment.scope_type == "PROGRAM",
                            UserRoleAssignment.scope_id == program_id,
                            UserRoleAssignment.removed_at.is_(None),
                        )
                    )
                )
                for assignment in revoke_result.scalars().all():
                    assignment.removed_at = datetime.now(timezone.utc)
                await self._session.flush()

                from app.modules.iam.service.permission_service import PermissionManifestBuilder

                await PermissionManifestBuilder(self._session).invalidate(previous_user_id)

            user_svc = UserService(self._session)
            await user_svc.assign_role(user_id, pc_role.id, "PROGRAM", program_id, assigned_by)

        return program
