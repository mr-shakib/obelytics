"""
Authoritative permission and role definitions for Obelytics.

Imported by both the seed script (scripts/seed_superadmin.py) and the
test fixtures (tests/conftest.py) to ensure they stay in sync.
"""

ALL_PERMISSIONS: list[dict] = [
    # ── IAM / System ──────────────────────────────────────────────────────────
    {"code": "system.organization.configure", "module": "org",          "description": "Configure organization settings"},
    {"code": "department.create",             "module": "org",          "description": "Create departments"},
    {"code": "department.update",             "module": "org",          "description": "Update departments"},
    {"code": "department.archive",            "module": "org",          "description": "Archive departments"},
    {"code": "program.create",                "module": "org",          "description": "Create programs"},
    {"code": "program.read",                  "module": "org",          "description": "Read programs"},
    {"code": "program.update",                "module": "org",          "description": "Update programs"},
    {"code": "program.archive",               "module": "org",          "description": "Archive programs"},
    {"code": "user.create",                   "module": "iam",          "description": "Create users"},
    {"code": "user.read",                     "module": "iam",          "description": "View user list"},
    {"code": "user.update",                   "module": "iam",          "description": "Update users"},
    {"code": "user.delete",                   "module": "iam",          "description": "Delete users"},
    {"code": "user.role.assign",              "module": "iam",          "description": "Assign roles to users"},
    {"code": "system.roles.create",           "module": "iam",          "description": "Create custom roles"},
    {"code": "system.permissions.grant",      "module": "iam",          "description": "Grant permissions to roles"},
    {"code": "config.manage",                 "module": "ref_data",     "description": "Manage reference data"},
    {"code": "system.audit.read",             "module": "audit",        "description": "View audit logs"},
    # ── Curriculum ────────────────────────────────────────────────────────────
    {"code": "curriculum.create",             "module": "curriculum",   "description": "Create curricula"},
    {"code": "curriculum.update",             "module": "curriculum",   "description": "Update curricula"},
    {"code": "curriculum.version",            "module": "curriculum",   "description": "Version curricula"},
    {"code": "curriculum.read",               "module": "curriculum",   "description": "Read curricula"},
    {"code": "course.create",                 "module": "curriculum",   "description": "Create courses"},
    {"code": "course.update",                 "module": "curriculum",   "description": "Update courses"},
    {"code": "batch.create",                  "module": "curriculum",   "description": "Create batches"},
    {"code": "section_offering.create",       "module": "curriculum",   "description": "Create section offerings"},
    {"code": "section_offering.manage_own",   "module": "curriculum",   "description": "Create section offerings for courses you lead"},
    {"code": "faculty_assignment.create",     "module": "curriculum",   "description": "Assign faculty"},
    {"code": "faculty_assignment.section_teacher", "module": "curriculum", "description": "Assign section teachers for courses you lead"},
    # ── OBE ───────────────────────────────────────────────────────────────────
    {"code": "mission.create",                "module": "obe",          "description": "Create program missions"},
    {"code": "mission.update",                "module": "obe",          "description": "Update/archive program missions"},
    {"code": "mission.read",                  "module": "obe",          "description": "Read program missions"},
    {"code": "peo.create",                    "module": "obe",          "description": "Create program educational objectives"},
    {"code": "peo.update",                    "module": "obe",          "description": "Update/archive PEOs and their mappings"},
    {"code": "peo.read",                      "module": "obe",          "description": "Read program educational objectives"},
    {"code": "po.create",                     "module": "obe",          "description": "Create program outcomes"},
    {"code": "po.update",                     "module": "obe",          "description": "Update program outcomes"},
    {"code": "po.archive",                    "module": "obe",          "description": "Archive program outcomes"},
    {"code": "po.read",                       "module": "obe",          "description": "Read program outcomes"},
    {"code": "co.create",                     "module": "obe",          "description": "Create course outcomes"},
    {"code": "co.update",                     "module": "obe",          "description": "Update course outcomes"},
    {"code": "co.read",                       "module": "obe",          "description": "Read course outcomes"},
    {"code": "mapping.co_po.create",          "module": "obe",          "description": "Create CO-PO mappings"},
    {"code": "mapping.co_po.update",          "module": "obe",          "description": "Update CO-PO mappings"},
    {"code": "mapping.co_po.read",            "module": "obe",          "description": "Read CO-PO mappings"},
    {"code": "mapping.co_cp.manage",          "module": "obe",          "description": "Author CO-CP mappings"},
    {"code": "mapping.co_ca.manage",          "module": "obe",          "description": "Author CO-CA mappings"},
    {"code": "mapping.co_kp.manage",          "module": "obe",          "description": "Author CO-KP mappings"},
    # ── Assessment ────────────────────────────────────────────────────────────
    {"code": "assessment.configure",          "module": "assessment",   "description": "Configure assessments"},
    {"code": "assessment.publish_config",     "module": "assessment",   "description": "Publish assessment config"},
    {"code": "assessment.read",               "module": "assessment",   "description": "Read assessment configuration"},
    {"code": "marks.enter",                   "module": "assessment",   "description": "Enter student marks"},
    {"code": "marks.update",                  "module": "assessment",   "description": "Update student marks"},
    {"code": "marks.read.all",                "module": "assessment",   "description": "Read all marks in program"},
    {"code": "marks.read.section",            "module": "assessment",   "description": "Read marks for assigned section"},
    {"code": "result.submit",                 "module": "assessment",   "description": "Submit results for approval"},
    {"code": "result.approve.ml",             "module": "assessment",   "description": "Approve results (ML step)"},
    {"code": "result.reject.ml",              "module": "assessment",   "description": "Reject results (ML step)"},
    {"code": "result.approve.pc",             "module": "assessment",   "description": "Approve results (PC step)"},
    {"code": "result.publish",                "module": "assessment",   "description": "Publish results"},
    {"code": "result.read.section",           "module": "assessment",   "description": "Read results for assigned section"},
    {"code": "enrollment.manage_own",         "module": "assessment",   "description": "Enroll/unenroll students in your assigned sections"},
    # ── Attainment ────────────────────────────────────────────────────────────
    {"code": "attainment.configure",          "module": "attainment",   "description": "Configure attainment thresholds"},
    {"code": "attainment.initiate",           "module": "attainment",   "description": "Initiate attainment run"},
    {"code": "attainment.publish",            "module": "attainment",   "description": "Publish attainment run"},
    {"code": "attainment.read",               "module": "attainment",   "description": "Read attainment results"},
    # ── CQI (Continuous Quality Improvement) ──────────────────────────────────
    {"code": "cqi.read",                      "module": "cqi",          "description": "View attainment gaps and CQI summary"},
    {"code": "cqi.gap.waive",                 "module": "cqi",          "description": "Waive an attainment gap with a documented reason"},
    # ── Integrity (assessment integrity auditor) ──────────────────────────────
    {"code": "integrity.read",                "module": "integrity",    "description": "View question papers and AI question audits"},
    {"code": "integrity.manage",              "module": "integrity",    "description": "Upload question papers, run audits, review AI judgments"},
    # ── Reporting ─────────────────────────────────────────────────────────────
    {"code": "report.generate",               "module": "reporting",    "description": "Generate all reports"},
    {"code": "report.co.generate",            "module": "reporting",    "description": "Generate CO reports"},
    {"code": "report.assessment.generate",    "module": "reporting",    "description": "Generate assessment reports"},
    # ── Accreditation ─────────────────────────────────────────────────────────
    {"code": "accreditation.cycle.create",    "module": "accreditation","description": "Create accreditation cycles"},
    {"code": "accreditation.read",            "module": "accreditation","description": "View accreditation cycles and criteria"},
    {"code": "accreditation.manage",          "module": "accreditation","description": "Manage accreditation cycles, criteria, and mappings"},
    # ── Approval ──────────────────────────────────────────────────────────────
    {"code": "approval.inbox.read",           "module": "approval",     "description": "View approval inbox and add review comments"},
    # ── FYDP (Final Year Design Project) ──────────────────────────────────────
    {"code": "fydp.read",                     "module": "fydp",         "description": "View all FYDP groups, boards and progress in your programs"},
    {"code": "fydp.manage",                   "module": "fydp",         "description": "Run the FYDP: groups, supervisors, boards, phase decisions, result compilation"},
    {"code": "fydp.evaluate",                 "module": "fydp",         "description": "Supervise or examine the FYDP groups you are assigned to"},
    {"code": "fydp.marks.upload",             "module": "fydp",         "description": "Upload the FYDP marks file (marks per CO) for every section of an FYDP course"},
    # ── IQAC (quality assurance) ─────────────────────────────────────────────
    {"code": "iqac.read",                     "module": "iqac",         "description": "View quality standards, criteria coverage and verified evidence"},
    {"code": "iqac.evidence.upload",          "module": "iqac",         "description": "Upload evidence documents for your department and link them to criteria"},
    {"code": "iqac.evidence.verify",          "module": "iqac",         "description": "Verify or reject evidence documents; manage every department's evidence"},
    {"code": "iqac.framework.manage",         "module": "iqac",         "description": "Install and edit quality frameworks, standards and criteria"},
    {"code": "iqac.plan.manage",              "module": "iqac",         "description": "Write the IQAC work plan: plans, activities, owners and due dates"},
    {"code": "iqac.plan.approve",             "module": "iqac",         "description": "Approve and close the IQAC work plan"},
    {"code": "iqac.cqi.manage",               "module": "iqac",         "description": "Run the IQAC's CQI register and meetings: raise, review and close improvement items"},
    {"code": "iqac.survey.manage",            "module": "iqac",         "description": "Run stakeholder surveys: write them, open them to respondents, read and file the results"},
    # ── Student self-service ──────────────────────────────────────────────────
    {"code": "student.profile.read.own",      "module": "iam",          "description": "View own student profile"},
    {"code": "student.curriculum.read.own",   "module": "curriculum",   "description": "View own enrolled curriculum"},
    {"code": "student.course.read.own",       "module": "curriculum",   "description": "View own enrolled courses"},
    {"code": "student.po.read.own",           "module": "obe",          "description": "View POs for own program"},
    {"code": "student.co.read.own",           "module": "obe",          "description": "View COs for own courses"},
    {"code": "student.marks.read.own",        "module": "assessment",   "description": "View own published marks"},
    {"code": "student.result.read.own",       "module": "assessment",   "description": "View own published results"},
    {"code": "student.fydp.own",              "module": "fydp",         "description": "View own FYDP group and submit deliverable links"},
    # ── Notifications ─────────────────────────────────────────────────────────
    {"code": "notification.read.own",         "module": "notification", "description": "View and manage own notifications"},
]

_SA = "Super Admin"
_PC = "Program Coordinator"
_ML = "Module Leader"
_ST = "Section Teacher"
_S  = "Student"
_FC = "FYDP Committee"
_EE = "External Examiner"
_IQD = "IQAC Director"
_IQO = "IQAC Officer"
_QAF = "Department QA Focal Person"
_EXR = "External Reviewer"

ROLES: list[dict] = [
    {
        "name": _SA,
        "description": "Full system access",
        "permissions": [p["code"] for p in ALL_PERMISSIONS],
    },
    {
        "name": _PC,
        "description": "Full application access for assigned programs",
        # Reviewing evidence and editing the quality framework belong to the IQAC, which
        # stands apart from the programs it reviews; coordinators read and upload.
        "permissions": [
            p["code"] for p in ALL_PERMISSIONS
            if p["code"] not in (
                "iqac.evidence.verify", "iqac.framework.manage",
                "iqac.plan.manage", "iqac.plan.approve", "iqac.cqi.manage",
                "iqac.survey.manage",
            )
        ],
    },
    {
        "name": _ML,
        "description": "Reviews COs and marks for assigned courses",
        "permissions": [
            "curriculum.read", "po.read", "program.read",
            "course.update",
            "section_offering.manage_own", "faculty_assignment.section_teacher",
            "co.read", "co.create", "co.update",
            "mapping.co_po.read", "mapping.co_po.create", "mapping.co_po.update",
            "mapping.co_cp.manage",
            "mapping.co_ca.manage",
            "mapping.co_kp.manage",
            "assessment.configure", "assessment.publish_config", "assessment.read",
            "enrollment.manage_own",
            "marks.enter", "marks.update", "marks.read.section",
            "result.submit", "result.approve.ml", "result.reject.ml", "result.read.section",
            "attainment.read",
            "cqi.read",
            "integrity.read", "integrity.manage",
            "report.co.generate", "report.assessment.generate",
            "accreditation.read",
            "approval.inbox.read",
            "fydp.evaluate",
            "notification.read.own",
        ],
    },
    {
        "name": _ST,
        "description": "Creates COs and enters marks for assigned sections",
        "permissions": [
            "curriculum.read", "po.read", "program.read",
            "co.create", "co.update", "co.read",
            "mapping.co_po.read",
            "mapping.co_cp.manage", "mapping.co_ca.manage", "mapping.co_kp.manage",
            "assessment.read",
            "enrollment.manage_own",
            "marks.enter", "marks.update",
            "result.submit", "result.read.section",
            "attainment.read",
            "cqi.read",
            "integrity.read", "integrity.manage",
            "approval.inbox.read",
            "fydp.evaluate",
            "notification.read.own",
        ],
    },
    {
        "name": _S,
        "description": "View own academic records",
        "permissions": [
            "student.profile.read.own",
            "student.curriculum.read.own",
            "student.course.read.own",
            "student.po.read.own",
            "student.co.read.own",
            "student.marks.read.own",
            "student.result.read.own",
            "student.fydp.own",
            "notification.read.own",
        ],
    },
    {
        "name": _FC,
        "description": "Uploads the final FYDP marks (per CO) for FYDP courses",
        "permissions": [
            "program.read", "curriculum.read", "po.read", "co.read", "mapping.co_po.read",
            "assessment.read", "attainment.read",
            "fydp.read", "fydp.manage", "fydp.evaluate", "fydp.marks.upload",
            "notification.read.own",
        ],
    },
    {
        "name": _EE,
        "description": "Examines the FYDP final defenses they are assigned to",
        "permissions": [
            "fydp.evaluate",
            "notification.read.own",
        ],
    },
    {
        "name": _IQD,
        "description": "Leads the IQAC: quality frameworks, evidence review, the institution's quality status",
        "permissions": [
            "iqac.read", "iqac.evidence.upload", "iqac.evidence.verify", "iqac.framework.manage",
            "iqac.plan.manage", "iqac.plan.approve", "iqac.cqi.manage", "iqac.survey.manage",
            "notification.read.own",
        ],
    },
    {
        "name": _IQO,
        "description": "Runs the IQAC's daily work: collects and verifies evidence from every department",
        "permissions": [
            "iqac.read", "iqac.evidence.upload", "iqac.evidence.verify", "iqac.plan.manage",
            "iqac.cqi.manage", "iqac.survey.manage",
            "notification.read.own",
        ],
    },
    {
        "name": _QAF,
        "description": "Uploads and maintains their department's quality evidence",
        "permissions": [
            "iqac.read", "iqac.evidence.upload",
            "notification.read.own",
        ],
    },
    {
        "name": _EXR,
        "description": "Reads the standards and verified evidence (read-only, e.g. for an accreditation visit)",
        "permissions": [
            "iqac.read",
            "notification.read.own",
        ],
    },
]

ROLE_NAMES = [r["name"] for r in ROLES]
