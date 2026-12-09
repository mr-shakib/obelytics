export const queryKeys = {
  // Auth
  me: ["me"] as const,

  // Organization
  org: { all: ["org"] as const },
  faculties: { all: ["faculties"] as const },
  departments: {
    all: ["departments"] as const,
    list: (filters?: Record<string, unknown>) => ["departments", "list", filters] as const,
    detail: (id: string) => ["departments", id] as const,
  },
  programs: {
    all: ["programs"] as const,
    list: (filters?: Record<string, unknown>) => ["programs", "list", filters] as const,
    detail: (id: string) => ["programs", id] as const,
  },

  // IAM
  users: {
    all: ["users"] as const,
    list: (filters?: Record<string, unknown>) => ["users", "list", filters] as const,
    detail: (id: string) => ["users", id] as const,
    roles: (id: string) => ["users", id, "roles"] as const,
    facultyRoster: ["users", "faculty-roster"] as const,
  },
  roles: {
    all: ["roles"] as const,
    list: () => ["roles", "list"] as const,
    detail: (id: string) => ["roles", id] as const,
    withPermissions: ["roles", "with-permissions"] as const,
    allPermissions: ["roles", "permissions", "all"] as const,
  },

  // Reference Data
  refData: {
    bloomDomains: ["ref-data", "bloom-domains"] as const,
    bloomLevels:  ["ref-data", "bloom-levels"] as const,
    assessmentTypes: ["ref-data", "assessment-types"] as const,
    poTypes: ["ref-data", "po-types"] as const,
    complexProblems: ["ref-data", "complex-problems"] as const,
    complexActivities: ["ref-data", "complex-activities"] as const,
    knowledgeProfiles: ["ref-data", "knowledge-profiles"] as const,
    all: ["ref-data"] as const,
  },

  // Curriculum
  curricula: {
    all: ["curricula"] as const,
    list: (filters?: Record<string, unknown>) => ["curricula", "list", filters] as const,
    detail: (id: string) => ["curricula", id] as const,
    terms: (id: string) => ["curricula", id, "terms"] as const,
    courseSlots: (id: string) => ["curricula", id, "course-slots"] as const,
  },
  courses: {
    all: ["courses"] as const,
    list: (filters?: Record<string, unknown>) => ["courses", "list", filters] as const,
    detail: (id: string) => ["courses", id] as const,
  },
  courseCategories: {
    all: ["course-categories"] as const,
  },
  courseBloomDomains: {
    byCourse: (courseId: string) => ["courses", courseId, "bloom-domains"] as const,
  },
  courseAssessmentTools: {
    byCourse: (courseId: string, curriculumId: string) =>
      ["courses", courseId, "assessment-tools", curriculumId] as const,
  },
  courseObjectives: {
    byCourse: (courseId: string) => ["courses", courseId, "objectives"] as const,
  },
  courseLearningMaterials: {
    byCourse: (courseId: string) => ["courses", courseId, "learning-materials"] as const,
  },
  courseLessonPlan: {
    byCourse: (courseId: string, curriculumId: string) =>
      ["courses", courseId, "lesson-plan", curriculumId] as const,
  },
  courseAssessmentPattern: {
    byCourse: (courseId: string, curriculumId: string) =>
      ["courses", courseId, "assessment-pattern", curriculumId] as const,
  },
  courseBloomMarks: {
    byCourse: (courseId: string, curriculumId: string) =>
      ["courses", courseId, "bloom-marks", curriculumId] as const,
  },
  coursePrerequisites: {
    byCourse: (courseId: string) => ["courses", courseId, "prerequisites"] as const,
  },
  batches: {
    all: ["batches"] as const,
    list: (filters?: Record<string, unknown>) => ["batches", "list", filters] as const,
    detail: (id: string) => ["batches", id] as const,
    terms: (id: string) => ["batches", id, "terms"] as const,
    semesterPlan: (id: string) => ["batches", id, "semester-plan"] as const,
    termOfferings: (batchId: string, termId: string) => ["batches", batchId, "terms", termId, "offerings"] as const,
  },
  academicTerms: {
    all: ["academic-terms"] as const,
    list: (filters?: Record<string, unknown>) => ["academic-terms", "list", filters] as const,
  },
  sections: {
    all: ["sections"] as const,
  },
  sectionOfferings: {
    all: ["section-offerings"] as const,
    byCourse: (courseId: string) => ["section-offerings", "course", courseId] as const,
    dependents: (offeringId: string) => ["section-offerings", "dependents", offeringId] as const,
  },
  facultyAssignments: {
    byOfferings: (offeringIds: string[]) => ["faculty-assignments", "by-offerings", offeringIds] as const,
    byOffering: (offeringId: string) => ["faculty-assignments", "offering", offeringId] as const,
    mySections: ["faculty-assignments", "my-sections"] as const,
  },
  moduleLeaderAssignments: {
    byBatchTerm: (batchId: string, termId: string) => ["module-leader-assignments", batchId, termId] as const,
    mine: ["module-leader-assignments", "mine"] as const,
  },

  // OBE
  programMissions: {
    all: ["program-missions"] as const,
    byProgram: (programId: string) => ["program-missions", "program", programId] as const,
  },
  peos: {
    all: ["peos"] as const,
    byProgram: (programId: string) => ["peos", "program", programId] as const,
    poMappings: (peoId: string) => ["peos", peoId, "po-mappings"] as const,
    missionMappings: (peoId: string) => ["peos", peoId, "mission-mappings"] as const,
  },
  programOutcomes: {
    all: ["program-outcomes"] as const,
    list: (filters?: Record<string, unknown>) => ["program-outcomes", "list", filters] as const,
    detail: (id: string) => ["program-outcomes", id] as const,
    byVersion: (versionId: string) => ["program-outcomes", "version", versionId] as const,
    knowledgeProfiles: (programId: string, poVersionId?: string | null) =>
      ["program-outcomes", "knowledge-profiles", programId, poVersionId ?? null] as const,
  },
  poVersions: {
    all: ["po-versions"] as const,
    list: () => ["po-versions", "list"] as const,
    detail: (id: string) => ["po-versions", id] as const,
  },
  courseOutcomes: {
    all: ["course-outcomes"] as const,
    list: (curriculumId?: string, courseId?: string) =>
      ["course-outcomes", "list", curriculumId, courseId] as const,
    detail: (id: string) => ["course-outcomes", id] as const,
  },
  coPoMappings: {
    all: ["co-po-mappings"] as const,
    list: (filters?: Record<string, unknown>) => ["co-po-mappings", "list", filters] as const,
    detail: (id: string) => ["co-po-mappings", id] as const,
    entries: (id: string) => ["co-po-mappings", id, "entries"] as const,
    byCourse: (curriculumId: string, courseId: string) => ["co-po-mappings", "by-course", curriculumId, courseId] as const,
    validation: (id: string) => ["co-po-mappings", id, "validation"] as const,
  },
  complexMappings: {
    byCo: (kind: "cp" | "ca" | "kp", coId: string) => ["complex-mappings", kind, coId] as const,
  },

  // Assessment
  students: {
    all: ["students"] as const,
    list: (filters?: Record<string, unknown>) => ["students", "list", filters] as const,
  },
  enrollments: {
    roster: (offeringId: string) => ["enrollments", "roster", offeringId] as const,
  },
  assessments: {
    all: ["assessments"] as const,
    list: (filters?: Record<string, unknown>) => ["assessments", "list", filters] as const,
    detail: (id: string) => ["assessments", id] as const,
  },
  marks: {
    byAssessment: (assessmentId: string) => ["marks", "assessment", assessmentId] as const,
    byEnrollment: (enrollmentId: string) => ["marks", "enrollment", enrollmentId] as const,
  },
  marksheets: {
    questions: (offeringId: string, examType: string) => ["marksheets", offeringId, "questions", examType] as const,
    grid: (offeringId: string, examType: string) => ["marksheets", offeringId, "grid", examType] as const,
    attainment: (offeringId: string) => ["marksheets", offeringId, "attainment"] as const,
    gradeDistribution: (offeringId: string) => ["marksheets", offeringId, "grade-distribution"] as const,
  },
  results: {
    all: ["results"] as const,
    byOffering: (offeringId: string) => ["results", "offering", offeringId] as const,
    submissions: (filters?: Record<string, unknown>) => ["results", "submissions", filters] as const,
  },
  endReports: {
    byOffering: (offeringId: string) => ["end-reports", offeringId] as const,
    pending: ["end-reports", "pending"] as const,
  },

  // Attainment
  attainment: {
    all: ["attainment"] as const,
    list: (filters?: Record<string, unknown>) => ["attainment", "list", filters] as const,
    run: (id: string) => ["attainment", "run", id] as const,
    trends: (programId: string) => ["attainment", "trends", programId] as const,
  },

  // Approvals
  approvals: {
    inbox: ["approvals", "inbox"] as const,
    detail: (id: string) => ["approvals", id] as const,
  },

  // Reports
  reports: {
    definitions: ["reports", "definitions"] as const,
    runs: (filters?: Record<string, unknown>) => ["reports", "runs", filters] as const,
    run: (id: string) => ["reports", "run", id] as const,
  },

  ai: {
    settings: ["ai", "settings"] as const,
    usage: (days: number) => ["ai", "usage", days] as const,
  },
  integrity: {
    sections: ["integrity", "sections"] as const,
    overview: (sectionId: string, examType: string) =>
      ["integrity", "overview", sectionId, examType] as const,
    evidence: (sectionId: string) => ["integrity", "evidence", sectionId] as const,
  },
  copilot: {
    conversations: ["copilot", "conversations"] as const,
    messages: (conversationId: string) => ["copilot", "conversations", conversationId, "messages"] as const,
  },

  // Accreditation
  accreditation: {
    all: ["accreditation"] as const,
    list: () => ["accreditation", "list"] as const,
    cycle: (id: string) => ["accreditation", "cycle", id] as const,
  },

  // Audit
  audit: {
    logs: (filters?: Record<string, unknown>) => ["audit", "logs", filters] as const,
  },

  // Notifications
  notifications: {
    inbox: (filters?: Record<string, unknown>) => ["notifications", "inbox", filters] as const,
    unreadCount: ["notifications", "unread-count"] as const,
  },
}
