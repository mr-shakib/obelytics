"""
The BAC (Bangladesh Accreditation Council) standards and criteria, as a template an
organization installs into its own IQAC framework and may then edit.

Source: a 2025 BAC accreditation training deck (ten standards; its criteria slides list
66 criteria, its summary table 63). Check the wording against BAC's official
"Accreditation Standards and Criteria" before an accreditation visit and edit the
installed copy to match. The "guidance" lines are suggestions of typical evidence,
written for this template, not BAC text.
"""
from typing import NamedTuple

CODE = "BAC"
NAME = "Bangladesh Accreditation Council (BAC): Standards and Criteria"
DESCRIPTION = (
    "Ten BAC standards and their criteria, installed from Obelytics' template (based on a "
    "2025 BAC training deck). Check each criterion against BAC's official manual and edit "
    "the wording here to match."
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
    Standard("1", "Governance", (
        Criterion("1-1", "Vision, mission and objectives of the program offering entity",
                  "Approved vision and mission statements; where they are published"),
        Criterion("1-2", "A well-communicated strategic plan",
                  "Approved strategic plan; minutes or notices showing it was shared"),
        Criterion("1-3", "Policy to receive and redress complaints of sexual harassment",
                  "Approved policy; complaints committee notice; how complaints are lodged"),
        Criterion("1-4", "Academic calendar maintained",
                  "Published academic calendars; evidence that terms followed them"),
        Criterion("1-5", "Class size policy",
                  "Approved class size policy; section sizes for recent terms"),
        Criterion("1-6", "IT-based student database or portfolio with contact details",
                  "Description or screenshots of the student information system"),
    )),
    Standard("2", "Leadership, Responsibility and Autonomy", (
        Criterion("2-1", "Leadership and organizational structure",
                  "Organogram; terms of reference of academic bodies"),
        Criterion("2-2", "Values that foster social responsibility and socio-cultural sensitivity",
                  "Code of values; reports of community and social activities"),
        Criterion("2-3", "Autonomy, with financial support, to introduce innovative approaches "
                         "and good practice",
                  "Delegation of authority; budget lines for academic innovation"),
    )),
    Standard("3", "Institutional Integrity and Transparency", (
        Criterion("3-1", "Transparent, fair and appropriate recruitment",
                  "Recruitment policy; selection board composition; advertisements"),
        Criterion("3-2", "Code of conduct and policy to promote ethical practice",
                  "Codes of conduct for faculty, staff and students; plagiarism policy"),
        Criterion("3-3", "Transparency and fairness in the admission process",
                  "Admission policy; published admission criteria and results"),
        Criterion("3-4", "Student handbook with program details",
                  "Current student handbook"),
        Criterion("3-5", "A well-designed, informative website",
                  "Website pages for the program, curriculum, faculty and notices"),
        Criterion("3-6", "Policy and procedure to redress student grievances",
                  "Grievance policy; grievance register; resolution records"),
    )),
    Standard("4", "Curriculum", (
        Criterion("4-1", "Curriculum design procedure with representation of stakeholders",
                  "Curriculum committee minutes; stakeholder workshop records"),
        Criterion("4-2", "Need-based, relevant, attainable and measurable program learning "
                         "outcomes (PLOs)",
                  "Approved PLO list; needs analysis or stakeholder survey"),
        Criterion("4-3", "PLOs developed within the scope of the mission and objectives",
                  "Mission–PEO–PLO mapping"),
        Criterion("4-4", "Graduate profile addressing the NQF and stakeholders' needs",
                  "Graduate profile; mapping to the Bangladesh NQF level descriptors"),
        Criterion("4-5", "Graduating credits and credit values comply with the NQF",
                  "Credit structure of the curriculum; NQF compliance check"),
        Criterion("4-6", "PLOs and courses are aligned",
                  "Course–PLO mapping matrix"),
        Criterion("4-7", "At least 25% of credits for general education, mapped with PLOs "
                         "and the NQF",
                  "General education course list with credits and PLO mapping"),
        Criterion("4-8", "Course file with a course plan for every course",
                  "Sample course files: outline, lesson plan, assessments, results"),
        Criterion("4-9", "Work-integrated learning opportunities",
                  "Internship or industrial attachment policy; placement records"),
    )),
    Standard("5", "Teaching, Learning and Assessment", (
        Criterion("5-1", "Teaching-learning practices with practical evidence and higher-order "
                         "thinking",
                  "Sample lesson plans and activities showing practice and critical thinking"),
        Criterion("5-2", "Student learning time and teaching-learning activities match the "
                         "credit value and cover all course learning outcomes",
                  "Course plans showing contact and self-study hours per CO"),
        Criterion("5-3", "Class schedule, attendance, and missed and make-up class records",
                  "Class routines; attendance sheets; make-up class register"),
        Criterion("5-4", "Students are informed about the assessment process",
                  "Course outlines with assessment schemes; notices"),
        Criterion("5-5", "Timely feedback on formative and continuous assessments",
                  "Marked scripts or feedback records with dates"),
        Criterion("5-6", "Final examination question papers are moderated",
                  "Moderation committee minutes; moderation forms"),
        Criterion("5-7", "Progression rules",
                  "Academic regulations on progression, probation and retakes"),
        Criterion("5-8", "Course learning outcomes, teaching-learning activities and assessment "
                         "methods are aligned",
                  "CO attainment reports; CO–assessment mapping"),
        Criterion("5-9", "Provision of tutorial classes",
                  "Tutorial schedules and attendance"),
        Criterion("5-10", "Diversity and flexibility for physically challenged students",
                  "Accommodation records; accessible assessment arrangements"),
    )),
    Standard("6", "Student Admission and Support Services", (
        Criterion("6-1", "Admission policy with the requisite qualifications",
                  "Admission policy and published eligibility criteria"),
        Criterion("6-2", "Administrative setup and policy for international students",
                  "International student office; policy; support records"),
        Criterion("6-3", "Facilities for sound physical and mental growth",
                  "Counselling services; sports and health facilities"),
        Criterion("6-4", "Orientation sessions for new students on the institution and program",
                  "Orientation programme schedule; attendance"),
        Criterion("6-5", "Academic guidance and counselling",
                  "Advisor assignment list; advising session records"),
        Criterion("6-6", "A well-organized alumni association",
                  "Alumni association constitution; event reports"),
        Criterion("6-7", "Co-curricular activities",
                  "Club list; activity reports"),
        Criterion("6-8", "Career counselling for graduating students",
                  "Career office activities; job fair reports"),
        Criterion("6-9", "A system to monitor student progress and achievement",
                  "Progress monitoring reports; at-risk student follow-up"),
        Criterion("6-10", "Policy to support physically challenged students",
                  "Approved support policy; facilities provided"),
    )),
    Standard("7", "Faculty and Professional Staff", (
        Criterion("7-1", "Qualified, professionally skilled and experienced faculty",
                  "Faculty list with qualifications and experience"),
        Criterion("7-2", "Salary structure with incentives",
                  "Approved salary structure; incentive policy"),
        Criterion("7-3", "Policy to support faculty in advanced studies",
                  "Study leave policy; faculty on higher studies"),
        Criterion("7-4", "Faculty and professional staff development policy",
                  "Training policy; workshop and training records"),
        Criterion("7-5", "Policy to evaluate the performance of faculty and staff",
                  "Appraisal policy; course evaluation summaries"),
        Criterion("7-6", "Workload distribution policy",
                  "Workload policy; teaching load per faculty member"),
        Criterion("7-7", "Practitioners appointed as guest speakers or adjunct faculty",
                  "Appointment letters; guest lecture records"),
        Criterion("7-8", "Faculty mix and teacher–student ratio",
                  "Faculty mix by rank; teacher–student ratio calculation"),
    )),
    Standard("8", "Facilities and Resources", (
        Criterion("8-1", "Policy for capacity-based student enrollment",
                  "Enrollment policy; capacity analysis"),
        Criterion("8-2", "An equipped, well-managed library",
                  "Library holdings; e-resource subscriptions; usage statistics"),
        Criterion("8-3", "Physical facilities in good condition, adequate and accessible",
                  "Room inventory; maintenance records; accessibility features"),
        Criterion("8-4", "Adequate laboratories, instructional technology, software and IT "
                         "facilities",
                  "Lab inventory; software licences; IT facility list"),
        Criterion("8-5", "Financial resources allocated",
                  "Program budget and expenditure"),
    )),
    Standard("9", "Research and Scholarly Activities", (
        Criterion("9-1", "Policy, with budget, to develop research capacity and culture",
                  "Research policy; research budget; funded projects"),
        Criterion("9-2", "Need-based research in external collaboration",
                  "Collaboration agreements; joint projects"),
        Criterion("9-3", "Policy and system to disseminate research findings",
                  "Seminars; journal; repository"),
        Criterion("9-4", "Intellectual contributions",
                  "Publication list; patents; conference papers"),
    )),
    Standard("10", "Monitoring, Evaluation and Continual Improvement", (
        Criterion("10-1", "A well-functioning IQAC",
                  "IQAC committee notice; meeting minutes; annual plan"),
        Criterion("10-2", "Stakeholder feedback collected and managed",
                  "Survey instruments; survey results; actions taken"),
        Criterion("10-3", "Monitoring and evaluation for sustainable quality assurance and "
                          "continual improvement, with benchmarks",
                  "CQI records; benchmarking report; action follow-up"),
        Criterion("10-4", "University–industry collaboration",
                  "Advisory board minutes; MoUs with industry"),
        Criterion("10-5", "Annual quality assurance report (AQAR)",
                  "Latest annual quality assurance report"),
    )),
)


def criteria_count() -> int:
    return sum(len(s.criteria) for s in STANDARDS)
