"""
The BAETE (Board of Accreditation for Engineering and Technical Education) accreditation
criteria, as a template an organization installs into its own IQAC framework and may then
edit. BAETE accredits engineering programs, so its coverage is read per department.

Source: BAETE's accreditation manual ACC-MAN-02 v3.0 (effective 1 July 2025), section 5:
nine criteria and their sub-criteria. The titles here are short summaries written for this
template, not BAETE's wording; check them against the manual before an accreditation visit
and edit the installed copy to match. The "guidance" lines suggest typical evidence and are
not BAETE text either.
"""
from typing import NamedTuple

CODE = "BAETE"
NAME = "Board of Accreditation for Engineering and Technical Education (BAETE): Criteria"
DESCRIPTION = (
    "The nine BAETE criteria and their sub-criteria (ACC-MAN-02 v3.0), installed from "
    "Obelytics' template. The titles are summaries: check each against BAETE's manual and "
    "edit the wording here to match."
)


class Criterion(NamedTuple):
    code: str
    title: str
    guidance: str


class Standard(NamedTuple):
    code: str
    title: str
    criteria: tuple[Criterion, ...]


STANDARDS: tuple[Standard, ...] = (
    Standard("1", "Program Educational Objectives", (
        Criterion("1.1", "PEOs are clear, concise, assessable and realistic",
                  "Published PEO statements; record of how they were defined"),
        Criterion("1.2", "PEOs are consistent with the institution's and department's vision "
                         "and mission",
                  "Vision and mission statements; PEO-to-mission mapping"),
        Criterion("1.3", "A system that tracks the attainment of PEOs, with feedback from "
                         "graduates and employers",
                  "Alumni and employer survey results; PEO attainment report"),
    )),
    Standard("2", "Program Outcomes and Assessment", (
        Criterion("2.1", "A defined process for setting the POs, equivalent to BAETE's twelve POs",
                  "PO statements; mapping of the program's POs to BAETE PO1–PO12"),
        Criterion("2.2", "Each course has quality requirements and supports its course outcomes",
                  "Course outlines with COs; CO–PO mapping"),
        Criterion("2.3", "Lecture plans with course outcomes, content and assessment",
                  "Lecture plans; course files"),
        Criterion("2.4", "Academic performance is monitored continuously",
                  "Result analyses; CO attainment reports"),
        Criterion("2.5", "Every PO is shown to be attained by graduation, by direct methods",
                  "PO attainment report for each graduating batch"),
    )),
    Standard("3", "Curriculum and Teaching-Learning Processes", (
        Criterion("3.1", "The curriculum meets the program-specific criteria",
                  "Curriculum mapped to the discipline's program criteria"),
        Criterion("3.2", "Breadth and depth of the curriculum",
                  "Curriculum structure; course distribution by year"),
        Criterion("3.3", "Required course areas: mathematics, sciences, computing, humanities "
                         "and social sciences",
                  "Credit distribution by course area"),
        Criterion("3.4", "The curriculum supports the attainment of the PEOs",
                  "Curriculum-to-PEO mapping"),
        Criterion("3.5", "Course outcomes correlate with program outcomes",
                  "CO–PO correlation matrix"),
        Criterion("3.6", "Mapping to knowledge profiles (WK1–WK9), complex problems (WP1–WP7), "
                         "complex activities (EA1–EA5) and the UN SDGs",
                  "WK, WP and EA mapping; SDG mapping of courses"),
        Criterion("3.7", "Effective teaching-learning and assessment tools",
                  "Teaching methods; assessment samples; rubrics"),
    )),
    Standard("4", "Interactions with the Industry", (
        Criterion("4.1", "Industry takes part in developing the curriculum",
                  "Industry advisory board minutes; industry feedback on the curriculum"),
        Criterion("4.2", "Students gain industrial experience",
                  "Internship and industrial attachment records; industry visits"),
    )),
    Standard("5", "Continuous Quality Improvement", (
        Criterion("5.1", "A functional quality assurance system",
                  "QA committee notice; meeting minutes"),
        Criterion("5.2", "The findings of the last accreditation review are addressed",
                  "Response to the last review; actions taken"),
        Criterion("5.3", "Students receive feedback periodically",
                  "Records of feedback given to students"),
        Criterion("5.4", "Continuous improvement of the PEOs",
                  "PEO review minutes; changes made"),
        Criterion("5.5", "POs are assessed and reviewed regularly",
                  "PO attainment reviews; actions on PO gaps"),
        Criterion("5.6", "The curriculum and teaching quality are reviewed regularly",
                  "Curriculum review minutes; course evaluation results"),
    )),
    Standard("6", "Students", (
        Criterion("6.1", "Published admission and transfer policies",
                  "Admission and credit transfer policies; where they are published"),
        Criterion("6.2", "Admission requirements",
                  "Admission criteria; admission test records"),
        Criterion("6.3", "Every student has an academic advisor",
                  "Advisor assignment list; advising records"),
        Criterion("6.4", "The workload leaves room for extra-curricular activities",
                  "Credit load per term; clubs and activities records"),
    )),
    Standard("7", "Faculty", (
        Criterion("7.1", "Enough full-time faculty",
                  "Faculty list with appointment type"),
        Criterion("7.2", "A blend of senior and junior faculty",
                  "Faculty list by rank"),
        Criterion("7.3", "Teacher–student ratio",
                  "Student enrolment and faculty strength by term"),
        Criterion("7.4", "Faculty design the curriculum and assessment",
                  "Curriculum committee minutes; question moderation records"),
        Criterion("7.5", "Faculty engage in research or professional activity",
                  "Publications; projects; professional memberships"),
        Criterion("7.6", "Faculty are trained in outcome-based education",
                  "OBE training records and certificates"),
    )),
    Standard("8", "Governance, Finance and Safety", (
        Criterion("8.1", "Officers and committees function as the statutes require",
                  "Statutes; committee notices and minutes"),
        Criterion("8.2", "Policies are put into practice",
                  "Policy documents; records of their application"),
        Criterion("8.3", "Adequate financial resources",
                  "Department budget; expenditure statements"),
        Criterion("8.4", "A safety plan that is practiced",
                  "Safety plan; drill records; laboratory safety rules"),
    )),
    Standard("9", "Academic Facilities and Technical Support", (
        Criterion("9.1", "A well-stocked library",
                  "Library holdings; e-resource subscriptions"),
        Criterion("9.2", "An adequate learning environment",
                  "Classroom list and capacity; facilities inventory"),
        Criterion("9.3", "Every student can work in the laboratories",
                  "Laboratory list, equipment and schedules"),
        Criterion("9.4", "Adequate computing and Internet access",
                  "Computer laboratory inventory; network capacity"),
    )),
)

# BAETE's twelve program outcomes (graduate attributes). Short labels written for this
# template; the full statements are in ACC-MAN-02 v3.0, section 5.2.
PROGRAM_OUTCOMES: tuple[tuple[str, str], ...] = (
    ("PO1", "Engineering knowledge"),
    ("PO2", "Problem analysis"),
    ("PO3", "Design and development of solutions"),
    ("PO4", "Investigation"),
    ("PO5", "Tool usage"),
    ("PO6", "The engineer and the world"),
    ("PO7", "Ethics"),
    ("PO8", "Individual and collaborative teamwork"),
    ("PO9", "Communication"),
    ("PO10", "Project management and finance"),
    ("PO11", "Lifelong learning"),
    ("PO12", "Entrepreneurship"),
)


def criteria_count() -> int:
    return sum(len(s.criteria) for s in STANDARDS)
