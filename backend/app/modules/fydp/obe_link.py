"""
How FYDP marks reach OBE attainment.

compile_offering
    Writes the decided FYDP marks of every group linked to a course offering into
    that offering, in the same two places the Fall 2025 importer fills:
    - the marksheet, one column per phase, CO and evaluator, holding each student's
      own marks. Per-student results (My Results, the public lookup, the report
      PDFs) are computed from it;
    - one locked assessment per CO (weight 100%, contribution 100%), which the
      attainment engine reads for the course-level CO and PO attainment.
    Both give a CO as marks obtained / maximum, and PO attainment follows from the
    course's CO–PO map. Nothing is published here: the offering's results go through
    the usual submit → approve → publish workflow, which runs the engine on publish.

apply_outcomes
    Creates the guidebook's 12 FYDP COs on the FYDP course of a curriculum and maps
    them to their POs, learning-domain levels, K, EP and EA — whatever the course
    does not have yet. The guidebook gives no CO wording, so a new CO gets a
    placeholder statement that says so. A CO the course already maps to POs keeps
    its mapping: the department's CO–PO map decides where marks count, and any
    difference from the guidebook is reported, not merged.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assessment.models import (
    Assessment,
    AssessmentCOWeight,
    MarksheetMark,
    MarksheetQuestion,
    ResultPublication,
    Student,
    StudentEnrollment,
    StudentMark,
)
from app.modules.audit.writer import write_audit_log
from app.modules.curriculum.models import Course, Curriculum, SectionOffering
from app.modules.fydp import schemas as s
from app.modules.fydp.exceptions import FYDPConflictError, FYDPInvalidError, FYDPNotFoundError
from app.modules.fydp.guidebook import PolicyRules, expand_domain_levels
from app.modules.fydp.models import (
    FYDPAttempt,
    FYDPCompiledAssessment,
    FYDPCompiledQuestion,
    FYDPGroup,
    FYDPGroupMember,
    FYDPMark,
)
from app.modules.fydp.service import Actor, FYDPService
from app.modules.obe.models import (
    COCAMapping,
    COCPMapping,
    COKPMapping,
    COPOMappingEntry,
    COPOMappingSet,
    CourseOutcome,
    CourseOutcomeBloomLevel,
    ProgramOutcome,
)
from app.modules.ref_data.models import (
    AssessmentType,
    BloomLevel,
    ComplexActivity,
    ComplexProblem,
    KnowledgeProfile,
)

_ASSESSMENT_TYPE_PREFERENCE = ("Project", "Thesis", "Presentation", "Viva")


async def compile_offering(
    db: AsyncSession, actor: Actor, offering_id: UUID
) -> s.CompileReport:
    svc = FYDPService(db)
    offering = (
        await db.execute(
            select(SectionOffering).where(
                SectionOffering.id == offering_id,
                SectionOffering.organization_id == actor.org_id,
            )
        )
    ).scalar_one_or_none()
    if offering is None:
        raise FYDPNotFoundError("Course offering not found.")
    program_id = (
        await db.execute(
            select(Curriculum.program_id).where(Curriculum.id == offering.curriculum_id)
        )
    ).scalar_one()
    svc._assert_manage(actor, program_id)

    publication = (
        await db.execute(
            select(ResultPublication).where(ResultPublication.section_offering_id == offering.id)
        )
    ).scalar_one_or_none()
    if publication is not None and publication.status != "DRAFT":
        raise FYDPConflictError(
            f"This offering's results are {publication.status.replace('_', ' ').lower()}. "
            "Return them to draft before compiling FYDP marks again."
        )

    compiled = list(
        (
            await db.execute(
                select(FYDPCompiledAssessment).where(
                    FYDPCompiledAssessment.section_offering_id == offering.id
                )
            )
        ).scalars().all()
    )
    compiled_ids = {c.assessment_id for c in compiled}
    others = (
        await db.execute(
            select(Assessment.name).where(
                Assessment.section_offering_id == offering.id,
                Assessment.id.not_in(compiled_ids) if compiled_ids else Assessment.id.is_not(None),
            )
        )
    ).scalars().all()
    if others:
        raise FYDPConflictError(
            "This offering already has other assessments ("
            + ", ".join(others[:5])
            + "). FYDP marks are compiled into an offering of their own."
        )
    compiled_question_ids = set(
        (
            await db.execute(
                select(FYDPCompiledQuestion.question_id).where(
                    FYDPCompiledQuestion.section_offering_id == offering.id
                )
            )
        ).scalars()
    )
    other_columns = (
        await db.execute(
            select(MarksheetQuestion.label).where(
                MarksheetQuestion.section_offering_id == offering.id,
                MarksheetQuestion.id.not_in(compiled_question_ids)
                if compiled_question_ids else MarksheetQuestion.id.is_not(None),
            ).order_by(MarksheetQuestion.exam_type.desc(), MarksheetQuestion.order_index)
        )
    ).scalars().all()
    if other_columns:
        raise FYDPConflictError(
            "This offering's marksheet already has other questions ("
            + ", ".join(other_columns[:5])
            + "). FYDP marks are compiled into an offering of their own."
        )

    # Latest decided attempt per (group, examined checkpoint) linked to this offering.
    attempts = (
        await db.execute(
            select(FYDPAttempt, FYDPGroup)
            .join(FYDPGroup, FYDPGroup.id == FYDPAttempt.group_id)
            .where(
                FYDPAttempt.section_offering_id == offering.id,
                FYDPAttempt.outcome.not_in(("OPEN", "CANCELLED")),
                FYDPGroup.organization_id == actor.org_id,
            )
        )
    ).all()
    latest: dict[tuple[UUID, str], FYDPAttempt] = {}
    groups: dict[UUID, FYDPGroup] = {}
    for attempt, group in attempts:
        rules = svc.rules(await svc._policy(group.policy_id))
        if not rules.checkpoint(attempt.checkpoint).marks_bearing:
            continue
        key = (group.id, attempt.checkpoint)
        if key not in latest or attempt.attempt_no > latest[key].attempt_no:
            latest[key] = attempt
            groups[group.id] = group
    if not latest:
        raise FYDPConflictError(
            "No decided FYDP phase is linked to this offering yet. Link the phase attempts to "
            "this offering, decide them, then compile."
        )

    # Every group compiled into one offering must contribute the same phases, so each
    # CO has one maximum for all students.
    phases_by_group: dict[UUID, set[str]] = defaultdict(set)
    rules_by_group: dict[UUID, PolicyRules] = {}
    for (gid, checkpoint), _ in latest.items():
        rules = svc.rules(await svc._policy(groups[gid].policy_id))
        rules_by_group[gid] = rules
        phases_by_group[gid].add(rules.checkpoint(checkpoint).phase)
    distinct = {frozenset(p) for p in phases_by_group.values()}
    if len(distinct) > 1:
        raise FYDPConflictError(
            "Groups linked to this offering are at different phases; compile each phase into "
            "its own offering."
        )

    co_max: dict[str, Decimal] = defaultdict(Decimal)
    co_phase_names: dict[str, list[str]] = defaultdict(list)
    any_gid = next(iter(rules_by_group))
    rules = rules_by_group[any_gid]
    phase_order = [x.code for x in rules.phases]
    phase_codes = sorted(next(iter(distinct)), key=phase_order.index)
    for phase_code in phase_codes:
        phase = rules.phase(phase_code)
        for co in phase.cos:
            co_max[co.co] += co.marks * 2  # supervisor + examiner
            co_phase_names[co.co].append(phase.name)

    cos = {
        c.code: c.id
        for c in (
            await db.execute(
                select(CourseOutcome).where(
                    CourseOutcome.curriculum_id == offering.curriculum_id,
                    CourseOutcome.course_id == offering.course_id,
                )
            )
        ).scalars()
    }
    missing = sorted(set(co_max) - set(cos), key=lambda c: int(c[2:]))
    if missing:
        raise FYDPConflictError(
            f"The course has no {', '.join(missing)}. Apply the guidebook outcomes to the "
            "course first."
        )

    type_rows = {
        t.name: t.id
        for t in (
            await db.execute(
                select(AssessmentType).where(
                    AssessmentType.organization_id == actor.org_id,
                    AssessmentType.is_active.is_(True),
                )
            )
        ).scalars()
    }
    type_id = next((type_rows[n] for n in _ASSESSMENT_TYPE_PREFERENCE if n in type_rows), None)
    if type_id is None:
        raise FYDPConflictError("Add an assessment type named 'Project' in reference data first.")

    # Each student's own marks: per CO for the assessments (supervisor + examiner, across
    # the phases compiled here), and per phase, evaluator and CO for the marksheet.
    phase_of_attempt = {
        a.id: rules_by_group[a.group_id].checkpoint(a.checkpoint).phase for a in latest.values()
    }
    totals: dict[UUID, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    given: dict[UUID, dict[tuple[str, str, str], Decimal]] = defaultdict(
        lambda: defaultdict(Decimal)
    )
    for m in (
        await db.execute(select(FYDPMark).where(FYDPMark.attempt_id.in_(list(phase_of_attempt))))
    ).scalars():
        value = Decimal(str(m.marks))
        totals[m.student_id][m.co_code] += value
        given[m.student_id][(phase_of_attempt[m.attempt_id], m.evaluator_role, m.co_code)] += value

    member_rows = (
        await db.execute(
            select(Student)
            .join(FYDPGroupMember, FYDPGroupMember.student_id == Student.id)
            .where(
                FYDPGroupMember.group_id.in_(list(groups)), FYDPGroupMember.status == "ACTIVE"
            )
        )
    ).scalars().all()
    enrollments = {
        e.student_id: e
        for e in (
            await db.execute(
                select(StudentEnrollment).where(
                    StudentEnrollment.section_offering_id == offering.id,
                    StudentEnrollment.status == "ACTIVE",
                )
            )
        ).scalars()
    }
    member_ids = {m.id for m in member_rows}
    compiled_students = [m for m in member_rows if m.id in enrollments]
    not_enrolled = [m for m in member_rows if m.id not in enrollments]
    without = [sid for sid in enrollments if sid not in member_ids]
    without_students = (
        (await db.execute(select(Student).where(Student.id.in_(without)))).scalars().all()
        if without else []
    )

    # Replace what an earlier compile wrote.
    if compiled_question_ids:
        await db.execute(delete(FYDPCompiledQuestion).where(
            FYDPCompiledQuestion.section_offering_id == offering.id
        ))
        await db.execute(
            delete(MarksheetMark).where(MarksheetMark.question_id.in_(compiled_question_ids))
        )
        await db.execute(
            delete(MarksheetQuestion).where(MarksheetQuestion.id.in_(compiled_question_ids))
        )
    if compiled_ids:
        await db.execute(delete(StudentMark).where(StudentMark.assessment_id.in_(compiled_ids)))
        await db.execute(
            delete(AssessmentCOWeight).where(AssessmentCOWeight.assessment_id.in_(compiled_ids))
        )
        await db.execute(delete(FYDPCompiledAssessment).where(
            FYDPCompiledAssessment.section_offering_id == offering.id
        ))
        await db.execute(delete(Assessment).where(Assessment.id.in_(compiled_ids)))

    for co_code in sorted(co_max, key=lambda c: int(c[2:])):
        assessment = Assessment(
            organization_id=actor.org_id,
            section_offering_id=offering.id,
            assessment_type_id=type_id,
            name=f"FYDP {' + '.join(co_phase_names[co_code])} · {co_code}"[:255],
            total_marks=co_max[co_code],
            weightage_percent=Decimal("100.00"),
            status="LOCKED",
        )
        db.add(assessment)
        await db.flush()
        db.add(
            AssessmentCOWeight(
                assessment_id=assessment.id,
                course_outcome_id=cos[co_code],
                contribution_percent=Decimal("100.00"),
            )
        )
        db.add(
            FYDPCompiledAssessment(
                organization_id=actor.org_id, section_offering_id=offering.id,
                co_code=co_code, assessment_id=assessment.id,
                compiled_by_user_id=actor.user_id,
            )
        )
        for st in compiled_students:
            db.add(
                StudentMark(
                    organization_id=actor.org_id,
                    assessment_id=assessment.id,
                    student_enrollment_id=enrollments[st.id].id,
                    marks_obtained=totals[st.id].get(co_code, Decimal("0")),
                    is_absent=False,
                    entered_by_user_id=actor.user_id,
                )
            )

    # The marksheet: one column per phase, CO and evaluator, as the board gave them.
    columns = 0
    for phase_code in phase_codes:
        phase = rules.phase(phase_code)
        examiner = "External examiner" if phase.examiner_kind == "EXTERNAL" else "Examiner"
        for co in phase.cos:
            for role, who in (("SUPERVISOR", "Supervisor"), ("EXAMINER", examiner)):
                columns += 1
                question = MarksheetQuestion(
                    organization_id=actor.org_id,
                    section_offering_id=offering.id,
                    exam_type="FINAL",
                    label=f"{phase.name} · {co.co} · {who}"[:50],
                    max_marks=co.marks,
                    course_outcome_id=cos[co.co],
                    order_index=columns,
                )
                db.add(question)
                await db.flush()
                db.add(FYDPCompiledQuestion(
                    organization_id=actor.org_id, section_offering_id=offering.id,
                    question_id=question.id,
                ))
                for st in compiled_students:
                    db.add(
                        MarksheetMark(
                            organization_id=actor.org_id,
                            question_id=question.id,
                            student_enrollment_id=enrollments[st.id].id,
                            marks_obtained=given[st.id].get(
                                (phase_code, role, co.co), Decimal("0")
                            ),
                            is_absent=False,
                            entered_by_user_id=actor.user_id,
                        )
                    )

    if publication is None:
        db.add(
            ResultPublication(
                organization_id=actor.org_id, section_offering_id=offering.id, status="DRAFT"
            )
        )
    write_audit_log(
        db, entity_type="section_offering", entity_id=offering.id,
        action="FYDP_MARKS_COMPILED", org_id=actor.org_id, actor_user_id=actor.user_id,
        extra={
            "groups": sorted(g.code for g in groups.values()),
            "students": len(compiled_students),
            "cos": sorted(co_max),
        },
    )
    await db.commit()

    def ref(st: Student) -> s.StudentRef:
        return s.StudentRef(
            id=st.id, student_id_number=st.student_id_number, full_name=st.full_name
        )

    return s.CompileReport(
        section_offering_id=offering.id,
        assessments_written=len(co_max),
        marksheet_columns_written=columns,
        students_compiled=len(compiled_students),
        members_not_enrolled=[ref(m) for m in not_enrolled],
        enrolled_without_fydp_marks=[ref(m) for m in without_students],
    )


def _candidates(code: str, kind: str) -> list[str]:
    """Reference codes differ between installations: EP1 / CEP1 / WP1, EA1 / CEA1 / CA1."""
    n = code[2:]
    if kind == "EP":
        return [code, f"CEP{n}", f"WP{n}", f"CP{n}"]
    return [code, f"CEA{n}", f"CA{n}", f"WA{n}"]


async def apply_outcomes(
    db: AsyncSession, actor: Actor, body: s.ApplyOutcomesRequest
) -> s.ApplyOutcomesReport:
    svc = FYDPService(db)
    curriculum = (
        await db.execute(
            select(Curriculum).where(
                Curriculum.id == body.curriculum_id, Curriculum.organization_id == actor.org_id
            )
        )
    ).scalar_one_or_none()
    if curriculum is None:
        raise FYDPNotFoundError("Curriculum not found.")
    svc._assert_manage(actor, curriculum.program_id)
    course = (
        await db.execute(
            select(Course).where(
                Course.id == body.course_id, Course.organization_id == actor.org_id
            )
        )
    ).scalar_one_or_none()
    if course is None:
        raise FYDPNotFoundError("Course not found.")
    if course.course_type != "THESIS_DEFENSE":
        raise FYDPInvalidError(
            f"{course.code} is a {course.course_type.lower()} course; the FYDP outcomes go on "
            "the final-year thesis/defense course."
        )

    policy = await svc.active_policy(actor.org_id)
    rules = svc.rules(policy)
    report = s.ApplyOutcomesReport(
        cos_created=[], cos_existing=[], po_mappings=0, po_kept=[], bloom_levels=0,
        knowledge_profiles=0, complex_problems=0, complex_activities=0, missing_reference=[],
    )

    phase_of: dict[str, list[str]] = defaultdict(list)
    for p in rules.phases:
        for c in p.cos:
            phase_of[c.co].append(p.name)

    existing = {
        c.code: c
        for c in (
            await db.execute(
                select(CourseOutcome).where(
                    CourseOutcome.curriculum_id == curriculum.id,
                    CourseOutcome.course_id == course.id,
                )
            )
        ).scalars()
    }
    pos: dict[str, UUID] = {}
    for po in (
        await db.execute(
            select(ProgramOutcome)
            .where(
                ProgramOutcome.program_id == curriculum.program_id,
                ProgramOutcome.status == "ACTIVE",
            )
            .order_by(ProgramOutcome.created_at.desc())
        )
    ).scalars():
        pos.setdefault(po.code, po.id)

    async def by_code(model, codes: list[str]) -> UUID | None:
        row = (
            await db.execute(
                select(model.id).where(
                    model.organization_id == actor.org_id, model.code.in_(codes)
                ).limit(1)
            )
        ).scalar_one_or_none()
        return row

    mapping_set = (
        await db.execute(
            select(COPOMappingSet).where(
                COPOMappingSet.curriculum_id == curriculum.id,
                COPOMappingSet.course_id == course.id,
            )
        )
    ).scalar_one_or_none()
    if mapping_set is None:
        mapping_set = COPOMappingSet(
            organization_id=actor.org_id, curriculum_id=curriculum.id, course_id=course.id,
            created_by_user_id=actor.user_id,
        )
        db.add(mapping_set)
        await db.flush()

    source = f"FYDP Guidebook v{policy.version}"
    for rule in rules.all_cos():
        phases = " and ".join(phase_of[rule.co])
        co = existing.get(rule.co)
        if co is None:
            co = CourseOutcome(
                organization_id=actor.org_id, curriculum_id=curriculum.id, course_id=course.id,
                code=rule.co,
                statement=(
                    f"[Statement to be entered from the course outline] {rule.co} — assessed in "
                    f"{phases} through {rule.assessment_tool.lower()}; maps to {rule.po}."
                ),
                created_by_user_id=actor.user_id,
            )
            db.add(co)
            await db.flush()
            report.cos_created.append(rule.co)
        else:
            report.cos_existing.append(rule.co)
        why = f"{source}: {rule.co} ({phases}) — {rule.assessment_tool}."

        po_id = pos.get(rule.po)
        mapped_to = list(
            (
                await db.execute(
                    select(ProgramOutcome.code)
                    .join(COPOMappingEntry,
                          COPOMappingEntry.program_outcome_id == ProgramOutcome.id)
                    .where(
                        COPOMappingEntry.mapping_set_id == mapping_set.id,
                        COPOMappingEntry.course_outcome_id == co.id,
                    )
                    .order_by(ProgramOutcome.code)
                )
            ).scalars()
        )
        if mapped_to:
            # The course's own CO–PO map wins; marks count where the department mapped them.
            if rule.po not in mapped_to:
                report.po_kept.append(
                    f"{rule.co} is mapped to {', '.join(mapped_to)} in the course; the "
                    f"guidebook maps it to {rule.po}. The course's mapping was kept."
                )
        elif po_id is None:
            report.missing_reference.append(f"{rule.po} (program outcome)")
        else:
            db.add(
                COPOMappingEntry(
                    mapping_set_id=mapping_set.id, course_outcome_id=co.id,
                    program_outcome_id=po_id, weight=3, justification=why,
                )
            )
            report.po_mappings += 1

        for level in expand_domain_levels(rule.domain):
            level_id = await by_code(BloomLevel, [level])
            if level_id is None:
                report.missing_reference.append(f"{level} (learning domain level)")
                continue
            if (
                await db.execute(
                    select(CourseOutcomeBloomLevel.id).where(
                        CourseOutcomeBloomLevel.course_outcome_id == co.id,
                        CourseOutcomeBloomLevel.bloom_level_id == level_id,
                    )
                )
            ).scalar_one_or_none() is None:
                db.add(CourseOutcomeBloomLevel(course_outcome_id=co.id, bloom_level_id=level_id))
                report.bloom_levels += 1

        for code in rule.knowledge:
            kp_id = await by_code(KnowledgeProfile, [code, f"W{code}"])
            if kp_id is None:
                report.missing_reference.append(f"{code} (knowledge profile)")
                continue
            if (
                await db.execute(
                    select(COKPMapping.id).where(
                        COKPMapping.course_outcome_id == co.id,
                        COKPMapping.knowledge_profile_id == kp_id,
                    )
                )
            ).scalar_one_or_none() is None:
                db.add(
                    COKPMapping(
                        organization_id=actor.org_id, course_outcome_id=co.id,
                        knowledge_profile_id=kp_id, justification=why,
                        created_by_user_id=actor.user_id,
                    )
                )
                report.knowledge_profiles += 1

        for code in rule.complex_problems:
            cp_id = await by_code(ComplexProblem, _candidates(code, "EP"))
            if cp_id is None:
                report.missing_reference.append(f"{code} (complex engineering problem)")
                continue
            if (
                await db.execute(
                    select(COCPMapping.id).where(
                        COCPMapping.course_outcome_id == co.id,
                        COCPMapping.complex_problem_id == cp_id,
                    )
                )
            ).scalar_one_or_none() is None:
                note = f" {rule.complex_problems_note}." if rule.complex_problems_note else ""
                db.add(
                    COCPMapping(
                        organization_id=actor.org_id, course_outcome_id=co.id,
                        complex_problem_id=cp_id, justification=why + note,
                        created_by_user_id=actor.user_id,
                    )
                )
                report.complex_problems += 1

        for code in rule.complex_activities:
            ca_id = await by_code(ComplexActivity, _candidates(code, "EA"))
            if ca_id is None:
                report.missing_reference.append(f"{code} (complex engineering activity)")
                continue
            if (
                await db.execute(
                    select(COCAMapping.id).where(
                        COCAMapping.course_outcome_id == co.id,
                        COCAMapping.complex_activity_id == ca_id,
                    )
                )
            ).scalar_one_or_none() is None:
                db.add(
                    COCAMapping(
                        organization_id=actor.org_id, course_outcome_id=co.id,
                        complex_activity_id=ca_id, justification=why,
                        created_by_user_id=actor.user_id,
                    )
                )
                report.complex_activities += 1

    report.missing_reference = sorted(set(report.missing_reference))
    write_audit_log(
        db, entity_type="course", entity_id=course.id, action="FYDP_OUTCOMES_APPLIED",
        org_id=actor.org_id, actor_user_id=actor.user_id,
        extra={
            "curriculum_id": str(curriculum.id),
            "created": report.cos_created,
            "po_mappings": report.po_mappings,
        },
    )
    await db.commit()
    return report
