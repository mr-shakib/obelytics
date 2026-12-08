"""Stakeholder surveys: written by the IQAC, answered anonymously through a public link.

A survey is a DRAFT while its questions are written, OPEN while it takes responses (its
link and QR code work), and CLOSED afterwards. Respondents need no account and nothing that
identifies them is stored: not a name, not an IP address. A random value kept by the
browser stops one device answering twice, and submissions from one address are capped per
hour (counted in Redis under a salted hash, never stored).

Rating questions are statements answered on a five-point agreement scale; the mean of all
ratings in a year's surveys is the stakeholder satisfaction part of the quality score.
"""
import hashlib
import secrets
from collections import defaultdict
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.audit.writer import write_audit_log
from app.modules.iqac.access import IqacAccess
from app.modules.iqac.exceptions import ConflictError, ForbiddenError, InvalidError, NotFoundError
from app.modules.iqac.models import Survey, SurveyQuestion, SurveyResponse
from app.modules.iqac.pdf import text_pdf
from app.modules.iqac.schemas import (
    PublicQuestion,
    PublicSubmission,
    PublicSurvey,
    QuestionInput,
    QuestionResponse,
    QuestionResult,
    SurveyCreate,
    SurveyDetail,
    SurveyResults,
    SurveySummary,
    SurveyTemplate,
    SurveyUpdate,
)
from app.modules.org.models import Department, Organization

_ENTITY = "iqac_survey"
SCALE = ("Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree")
AUDIENCE_LABELS = {
    "STUDENT": "Students", "ALUMNI": "Alumni", "EMPLOYER": "Employers",
    "FACULTY": "Faculty", "PARENT": "Parents and guardians", "OTHER": "Other stakeholders",
}
MAX_TEXT = 2000
PER_ADDRESS_PER_HOUR = 20


def _q(text: str, kind: str = "RATING", options: tuple[str, ...] = (), required=True):
    return QuestionInput(text=text, kind=kind, options=list(options), required=required)


_IMPROVE = _q("What one thing should the university do better?", "TEXT", required=False)

TEMPLATES: tuple[SurveyTemplate, ...] = (
    SurveyTemplate(
        key="student", title="Student satisfaction survey", audience="STUDENT",
        description="Teaching, assessment, advising and facilities, as students see them.",
        questions=[
            _q("Teachers explain the course material clearly."),
            _q("Course outcomes were explained at the start of each course."),
            _q("Assessments are fair and match what was taught."),
            _q("I receive useful feedback on my assessed work in time to improve."),
            _q("My academic advisor is available and helpful."),
            _q("The library and e-resources meet my needs."),
            _q("Classrooms and laboratories are adequate for learning."),
            _q("Internet and IT services on campus are reliable."),
            _q("Overall, I am satisfied with my program."),
            _q("Would you recommend this program to a friend?", "CHOICE",
               ("Yes", "No", "Not sure")),
            _IMPROVE,
        ],
    ),
    SurveyTemplate(
        key="alumni", title="Alumni survey", audience="ALUMNI",
        description="How well the program prepared graduates for work and further study.",
        questions=[
            _q("The program prepared me well for my career."),
            _q("The curriculum was relevant to the needs of my workplace."),
            _q("The program developed my communication skills."),
            _q("The program developed my ability to work in a team."),
            _q("The program taught me to act ethically and professionally."),
            _q("What is your current status?", "CHOICE",
               ("Employed", "Self-employed", "Higher studies", "Looking for work", "Other")),
            _q("How long did it take to find your first job after graduating?", "CHOICE",
               ("Before graduating", "Within 6 months", "6-12 months", "More than a year",
                "Not applicable")),
            _q("What should the program add or change?", "TEXT", required=False),
        ],
    ),
    SurveyTemplate(
        key="employer", title="Employer feedback survey", audience="EMPLOYER",
        description="Employers' view of the graduates they hire.",
        questions=[
            _q("Our graduates have sound technical knowledge for the job."),
            _q("Our graduates solve problems effectively."),
            _q("Our graduates communicate clearly, in writing and in speech."),
            _q("Our graduates work well in teams."),
            _q("Our graduates behave professionally and ethically."),
            _q("Overall, we are satisfied with the graduates we have hired."),
            _q("Would you hire graduates of this program again?", "CHOICE",
               ("Yes", "No", "Not sure")),
            _q("Which skills should graduates have that they lack today?", "TEXT",
               required=False),
        ],
    ),
    SurveyTemplate(
        key="faculty", title="Faculty satisfaction survey", audience="FACULTY",
        description="Workload, support for teaching and research, and governance.",
        questions=[
            _q("My teaching workload is reasonable."),
            _q("I have the support I need for research."),
            _q("Training and professional development opportunities are adequate."),
            _q("Teaching facilities and equipment are adequate."),
            _q("Decisions that affect my work are made openly and fairly."),
            _q("Overall, I am satisfied working here."),
            _IMPROVE,
        ],
    ),
)


def _today() -> date:
    return datetime.now(UTC).date()


def _scaled(mean: float) -> float:
    """A 1-5 mean as 0-100."""
    return round((mean - 1) / 4 * 100, 1)


def accepting(survey: Survey, today: date | None = None) -> bool:
    return survey.status == "OPEN" and (
        survey.closes_on is None or survey.closes_on >= (today or _today())
    )


def _validate_questions(questions: list[QuestionInput]) -> None:
    for q in questions:
        if q.kind == "CHOICE":
            options = [o.strip() for o in q.options if o.strip()]
            if len(options) < 2:
                raise InvalidError(f"“{q.text}” needs at least two options")
            if len(set(options)) != len(options):
                raise InvalidError(f"“{q.text}” has the same option twice")


class SurveyService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ── Reading ───────────────────────────────────────────────────────────────

    async def list_surveys(self, access: IqacAccess) -> list[SurveySummary]:
        query = select(Survey).where(Survey.organization_id == access.org_id)
        if not access.can_manage_surveys:
            query = query.where(Survey.status != "DRAFT")
        surveys = (await self.session.scalars(query.order_by(Survey.created_at.desc()))).all()
        return await self._summaries(list(surveys))

    async def detail(self, access: IqacAccess, survey_id: UUID) -> SurveyDetail:
        survey = await self._survey(access, survey_id)
        [summary] = await self._summaries([survey])
        questions = await self._questions(survey.id)
        return SurveyDetail(
            **summary.model_dump(),
            questions=[
                QuestionResponse(id=q.id, order_index=q.order_index, text=q.text, kind=q.kind,
                                 options=list(q.options or []), required=q.required)
                for q in questions
            ],
            can_manage=access.can_manage_surveys,
        )

    async def results(self, access: IqacAccess, survey_id: UUID) -> SurveyResults:
        survey = await self._survey(access, survey_id)
        [summary] = await self._summaries([survey])
        questions = await self._questions(survey.id)
        responses = (await self.session.scalars(
            select(SurveyResponse).where(SurveyResponse.survey_id == survey.id)
            .order_by(SurveyResponse.submitted_at)
        )).all()
        out = []
        for q in questions:
            key = str(q.id)
            given = [r.answers[key] for r in responses if r.answers.get(key) not in (None, "")]
            result = QuestionResult(id=q.id, text=q.text, kind=q.kind, answered=len(given),
                                    options=list(q.options or []))
            if q.kind == "RATING":
                ratings = [int(v) for v in given]
                result.distribution = [ratings.count(n) for n in range(1, 6)]
                result.mean = round(sum(ratings) / len(ratings), 2) if ratings else None
            elif q.kind == "CHOICE":
                result.distribution = [given.count(o) for o in result.options]
            else:
                result.comments = [str(v) for v in reversed(given)][:300]
            out.append(result)
        days: dict[date, int] = defaultdict(int)
        for r in responses:
            days[r.submitted_at.date()] += 1
        return SurveyResults(survey=summary, questions=out, by_day=sorted(days.items()))

    def templates(self) -> list[SurveyTemplate]:
        return list(TEMPLATES)

    # ── Writing ───────────────────────────────────────────────────────────────

    async def create(self, access: IqacAccess, data: SurveyCreate) -> SurveyDetail:
        self._require_manager(access)
        questions = list(data.questions)
        if data.template:
            template = next((t for t in TEMPLATES if t.key == data.template), None)
            if template is None:
                raise InvalidError("Unknown survey template")
            questions = questions or list(template.questions)
        _validate_questions(questions)
        await self._check_department(access, data.department_id)
        survey = Survey(
            organization_id=access.org_id, title=data.title.strip(),
            description=(data.description or "").strip() or None, audience=data.audience,
            academic_year=data.academic_year, department_id=data.department_id,
            closes_on=data.closes_on, status="DRAFT",
            public_token=secrets.token_urlsafe(18), created_by=access.user_id,
        )
        self.session.add(survey)
        await self.session.flush()
        self._replace_questions(access, survey, questions)
        self._log(access, survey, "IQAC_SURVEY_CREATED", extra={"template": data.template})
        await self.session.commit()
        return await self.detail(access, survey.id)

    async def update(self, access: IqacAccess, survey_id: UUID, data: SurveyUpdate):
        self._require_manager(access)
        survey = await self._survey(access, survey_id)
        if survey.status == "CLOSED":
            raise ConflictError("The survey is closed")
        changes = data.model_dump(exclude_unset=True)
        if changes.get("questions") is not None:
            if survey.status != "DRAFT":
                raise ConflictError("Questions can't change once the survey is open")
            _validate_questions(data.questions or [])
            await self._delete_questions(survey.id)
            self._replace_questions(access, survey, data.questions or [])
        if "department_id" in changes:
            await self._check_department(access, changes["department_id"])
            survey.department_id = changes["department_id"]
        if changes.get("title"):
            survey.title = changes["title"].strip()
        if changes.get("audience"):
            survey.audience = changes["audience"]
        if "description" in changes:
            survey.description = (changes["description"] or "").strip() or None
        if "closes_on" in changes:
            survey.closes_on = changes["closes_on"]
        survey.updated_at = datetime.now(UTC)
        await self.session.commit()
        return await self.detail(access, survey.id)

    async def open(self, access: IqacAccess, survey_id: UUID) -> SurveyDetail:
        self._require_manager(access)
        survey = await self._survey(access, survey_id)
        if survey.status != "DRAFT":
            raise ConflictError("Only a draft survey can be opened")
        if not await self._questions(survey.id):
            raise InvalidError("Add at least one question first")
        if survey.closes_on and survey.closes_on < _today():
            raise InvalidError("The closing date has passed")
        survey.status = "OPEN"
        survey.opened_at = datetime.now(UTC)
        self._log(access, survey, "IQAC_SURVEY_OPENED", before="DRAFT", after="OPEN")
        await self.session.commit()
        return await self.detail(access, survey.id)

    async def close(self, access: IqacAccess, survey_id: UUID) -> SurveyDetail:
        self._require_manager(access)
        survey = await self._survey(access, survey_id)
        if survey.status != "OPEN":
            raise ConflictError("Only an open survey can be closed")
        survey.status = "CLOSED"
        survey.closed_at = datetime.now(UTC)
        self._log(access, survey, "IQAC_SURVEY_CLOSED", before="OPEN", after="CLOSED")
        await self.session.commit()
        return await self.detail(access, survey.id)

    async def delete(self, access: IqacAccess, survey_id: UUID) -> None:
        self._require_manager(access)
        survey = await self._survey(access, survey_id)
        if survey.status != "DRAFT":
            raise ConflictError("Only a draft can be deleted; close an open survey instead")
        await self.session.delete(survey)
        await self.session.commit()

    async def file_results(self, access: IqacAccess, survey_id: UUID, criterion_ids):
        """File the results in the evidence vault as a PDF."""
        from app.modules.iqac.service import IqacService

        self._require_manager(access)
        if not access.can_upload:
            raise ForbiddenError("You may not upload evidence")
        results = await self.results(access, survey_id)
        s = results.survey
        if not s.responses:
            raise InvalidError("Nobody has answered yet")
        detail = await IqacService(self.session).upload(
            access, filename=f"survey-results-{s.academic_year}.pdf",
            content_type="application/pdf", body=self._results_pdf(results),
            title=f"Survey results: {s.title} ({s.responses} responses, "
                  f"{_today():%d %b %Y})"[:300],
            document_type="SURVEY", description="Generated from the survey's responses.",
            department_id=s.department_id, academic_year=s.academic_year,
            criterion_ids=criterion_ids,
        )
        survey = await self.session.get(Survey, survey_id)
        survey.results_document_id = detail.id
        await self.session.commit()
        return detail

    # ── Public ────────────────────────────────────────────────────────────────

    async def public(self, token: str) -> PublicSurvey:
        survey = await self._by_token(token)
        org = await self.session.get(Organization, survey.organization_id)
        questions = await self._questions(survey.id)
        return PublicSurvey(
            title=survey.title, description=survey.description,
            organization=org.name if org else "", audience=survey.audience,
            open=accepting(survey),
            questions=[
                PublicQuestion(id=q.id, text=q.text, kind=q.kind, options=list(q.options or []),
                               required=q.required)
                for q in questions
            ] if accepting(survey) else [],
        )

    async def submit(self, token: str, data: PublicSubmission, address: str | None) -> None:
        survey = await self._by_token(token)
        if not accepting(survey):
            raise ConflictError("This survey is no longer taking responses")
        await self._throttle(survey.id, address)
        questions = {q.id: q for q in await self._questions(survey.id)}
        answers: dict[str, int | str] = {}
        for qid, value in data.answers.items():
            q = questions.get(qid)
            if q is None:
                raise InvalidError("An answer is for a question not in this survey")
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    continue
            if q.kind == "RATING":
                if isinstance(value, str) or not 1 <= value <= 5:
                    raise InvalidError("Ratings are from 1 to 5")
            elif q.kind == "CHOICE":
                if value not in (q.options or []):
                    raise InvalidError(f"Choose one of the options for “{q.text}”")
            else:
                value = str(value)[:MAX_TEXT]
            answers[str(qid)] = value
        missing = [q.text for q in questions.values() if q.required and str(q.id) not in answers]
        if missing:
            raise InvalidError(f"Please answer: {missing[0]}")
        self.session.add(SurveyResponse(
            organization_id=survey.organization_id, survey_id=survey.id, answers=answers,
            client_token=data.client_token,
        ))
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError("This device has already answered the survey") from exc

    async def _throttle(self, survey_id: UUID, address: str | None) -> None:
        if not address:
            return
        digest = hashlib.sha256(f"{settings.SECRET_KEY}:{address}".encode()).hexdigest()[:24]
        key = f"iqac:survey:{survey_id}:{digest}"
        try:
            from app.core.redis_client import get_redis

            redis = await get_redis()
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 3600)
        except Exception:  # noqa: BLE001  Redis down: don't turn respondents away
            return
        if count > PER_ADDRESS_PER_HOUR:
            raise ConflictError("Too many responses from this network; try again later")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _require_manager(self, access: IqacAccess) -> None:
        if not access.can_manage_surveys:
            raise ForbiddenError("Only the IQAC runs surveys")

    async def _survey(self, access: IqacAccess, survey_id: UUID) -> Survey:
        survey = await self.session.get(Survey, survey_id)
        if (survey is None or survey.organization_id != access.org_id
                or (survey.status == "DRAFT" and not access.can_manage_surveys)):
            raise NotFoundError("Survey not found")
        return survey

    async def _by_token(self, token: str) -> Survey:
        survey = (await self.session.execute(
            select(Survey).where(Survey.public_token == token)
        )).scalar_one_or_none()
        if survey is None or survey.status == "DRAFT":
            raise NotFoundError("Survey not found")
        return survey

    async def _questions(self, survey_id: UUID) -> list[SurveyQuestion]:
        return list((await self.session.scalars(
            select(SurveyQuestion).where(SurveyQuestion.survey_id == survey_id)
            .order_by(SurveyQuestion.order_index)
        )).all())

    async def _delete_questions(self, survey_id: UUID) -> None:
        for q in await self._questions(survey_id):
            await self.session.delete(q)
        await self.session.flush()

    def _replace_questions(self, access, survey: Survey, questions: list[QuestionInput]) -> None:
        for n, q in enumerate(questions, start=1):
            self.session.add(SurveyQuestion(
                organization_id=access.org_id, survey_id=survey.id, order_index=n,
                text=q.text.strip(), kind=q.kind,
                options=[o.strip() for o in q.options if o.strip()] if q.kind == "CHOICE" else [],
                required=q.required,
            ))

    async def _check_department(self, access, department_id: UUID | None) -> None:
        if department_id is None:
            return
        dept = await self.session.get(Department, department_id)
        if dept is None or dept.organization_id != access.org_id:
            raise InvalidError("Department not found")

    async def _summaries(self, surveys: list[Survey]) -> list[SurveySummary]:
        if not surveys:
            return []
        ids = [s.id for s in surveys]
        counts = dict((await self.session.execute(
            select(SurveyResponse.survey_id, func.count(SurveyResponse.id))
            .where(SurveyResponse.survey_id.in_(ids)).group_by(SurveyResponse.survey_id)
        )).all())
        means = await rating_means(self.session, ids)
        dept_ids = {s.department_id for s in surveys if s.department_id}
        departments = dict((await self.session.execute(
            select(Department.id, Department.name).where(Department.id.in_(dept_ids))
        )).all()) if dept_ids else {}
        today = _today()
        return [
            SurveySummary(
                id=s.id, title=s.title, description=s.description, audience=s.audience,
                academic_year=s.academic_year, department_id=s.department_id,
                department_name=departments.get(s.department_id),
                # An open survey past its closing date no longer takes responses.
                status="CLOSED" if s.status == "OPEN" and not accepting(s, today) else s.status,
                public_token=s.public_token, closes_on=s.closes_on, opened_at=s.opened_at,
                closed_at=s.closed_at, responses=counts.get(s.id, 0),
                mean_rating=means.get(s.id, (None, 0))[0],
                results_document_id=s.results_document_id, created_at=s.created_at,
            )
            for s in surveys
        ]

    def _results_pdf(self, results: SurveyResults) -> bytes:
        s = results.survey
        lines = [
            f"{AUDIENCE_LABELS.get(s.audience, s.audience)} · academic year {s.academic_year}"
            + (f" · {s.department_name}" if s.department_name else ""),
            f"{s.responses} anonymous responses"
            + (f", mean rating {s.mean_rating:.2f} of 5" if s.mean_rating else "") + ".",
            f"Rating scale: 1 {SCALE[0]} to 5 {SCALE[4]}.",
            "",
        ]
        for n, q in enumerate(results.questions, start=1):
            lines.append(f"{n}. {q.text}")
            if q.kind == "RATING":
                dist = ", ".join(f"{v}: {c}" for v, c in zip(range(1, 6), q.distribution))
                mean = f"mean {q.mean:.2f}" if q.mean is not None else "no answers"
                lines.append(f"    {mean} ({q.answered} answers; {dist})")
            elif q.kind == "CHOICE":
                for option, count in zip(q.options, q.distribution):
                    share = f"{100 * count / q.answered:.0f}%" if q.answered else "0%"
                    lines.append(f"    {option}: {count} ({share})")
            else:
                lines.append(f"    {q.answered} comments")
                lines.extend(f"    - {c}" for c in q.comments[:40])
            lines.append("")
        return text_pdf(s.title, lines)

    def _log(self, access, survey: Survey, action: str, *, before=None, after=None, extra=None):
        write_audit_log(
            self.session, entity_type=_ENTITY, entity_id=survey.id, action=action,
            org_id=access.org_id, actor_user_id=access.user_id, before_status=before,
            after_status=after, extra=extra,
        )


async def rating_means(session: AsyncSession, survey_ids) -> dict[UUID, tuple[float, int]]:
    """Per survey: (mean of every rating answer, number of ratings)."""
    if not survey_ids:
        return {}
    rating_ids = {
        str(qid): sid for qid, sid in (await session.execute(
            select(SurveyQuestion.id, SurveyQuestion.survey_id).where(
                SurveyQuestion.survey_id.in_(survey_ids), SurveyQuestion.kind == "RATING")
        )).all()
    }
    totals: dict[UUID, list[int]] = defaultdict(lambda: [0, 0])
    for survey_id, answers in (await session.execute(
        select(SurveyResponse.survey_id, SurveyResponse.answers)
        .where(SurveyResponse.survey_id.in_(survey_ids))
    )).all():
        for qid, value in answers.items():
            if qid in rating_ids and isinstance(value, int):
                totals[survey_id][0] += value
                totals[survey_id][1] += 1
    return {sid: (round(t / n, 2), n) for sid, (t, n) in totals.items() if n}


async def _year_surveys(session, org_id: UUID, academic_year: str) -> list[Survey]:
    return list((await session.scalars(
        select(Survey).where(Survey.organization_id == org_id,
                             Survey.academic_year == academic_year,
                             Survey.status != "DRAFT")
        .order_by(Survey.opened_at)
    )).all())


async def satisfaction_for_year(
    session: AsyncSession, org_id: UUID, academic_year: str
) -> tuple[float | None, str]:
    surveys = await _year_surveys(session, org_id, academic_year)
    means = await rating_means(session, [s.id for s in surveys])
    ratings = sum(n for _, n in means.values())
    if not ratings:
        return None, f"No survey answers for {academic_year} yet"
    mean = sum(m * n for m, n in means.values()) / ratings
    responses = await session.scalar(
        select(func.count(SurveyResponse.id)).where(
            SurveyResponse.survey_id.in_([s.id for s in surveys]))
    ) or 0
    return _scaled(mean), (f"Mean rating {mean:.2f} of 5 across {responses} responses to "
                           f"{len(means)} survey{'s' if len(means) != 1 else ''}")


async def report_lines(session: AsyncSession, org_id: UUID, academic_year: str) -> list[str]:
    surveys = await _year_surveys(session, org_id, academic_year)
    if not surveys:
        return ["No surveys run in the year."]
    means = await rating_means(session, [s.id for s in surveys])
    counts = dict((await session.execute(
        select(SurveyResponse.survey_id, func.count(SurveyResponse.id))
        .where(SurveyResponse.survey_id.in_([s.id for s in surveys]))
        .group_by(SurveyResponse.survey_id)
    )).all())
    lines = []
    for s in surveys:
        mean = means.get(s.id)
        lines.append(f"  {s.title} ({AUDIENCE_LABELS.get(s.audience, s.audience).lower()}): "
                     f"{counts.get(s.id, 0)} responses"
                     + (f", mean rating {mean[0]:.2f} of 5" if mean else ""))
    return lines
