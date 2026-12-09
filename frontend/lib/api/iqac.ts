import { apiFetch, PUBLIC_API_URL } from "@/lib/api/client"

const API = `${PUBLIC_API_URL}/api/v1/iqac`

export type CoverageStatus = "MET" | "PARTIAL" | "PENDING" | "EXPIRED" | "MISSING"
export type EvidenceStatus = "PENDING_REVIEW" | "VERIFIED" | "REJECTED"
export type ExpiryState = "EXPIRED" | "EXPIRING"

export type CoverageCounts = { verified: number; pending: number; rejected: number; expired: number }

export type IqacCriterion = {
  id: string
  standard_id: string
  code: string
  title: string
  guidance: string | null
  min_evidence: number
  order_index: number
  coverage: CoverageStatus
  counts: CoverageCounts
  /** Open work-plan activities serving this criterion. */
  planned: number
}

export type IqacStandard = {
  id: string
  framework_id: string
  code: string
  title: string
  order_index: number
  criteria: IqacCriterion[]
  met: number
  total: number
}

export type FrameworkSummary = {
  id: string
  code: string
  name: string
  description: string | null
  standards: number
  criteria: number
  met: number
  partial: number
  pending: number
  expired: number
  missing: number
  readiness_pct: number
  /** Criteria not met that no open activity addresses. */
  unplanned_gaps: number
}

export type FrameworkDetail = FrameworkSummary & { standard_list: IqacStandard[] }

export type LinkedCriterion = {
  id: string
  code: string
  title: string
  framework_id: string
  framework_code: string
  standard_code: string
}

export type Evidence = {
  id: string
  title: string
  description: string | null
  document_type: string
  department_id: string | null
  department_name: string | null
  owner_user_id: string | null
  owner_name: string | null
  academic_year: string | null
  valid_until: string | null
  expiry: ExpiryState | null
  status: EvidenceStatus
  review_note: string | null
  reviewed_by_name: string | null
  reviewed_at: string | null
  current_version: number
  filename: string | null
  size_bytes: number | null
  criteria: LinkedCriterion[]
  can_edit: boolean
  can_review: boolean
  created_at: string
  updated_at: string
}

export type EvidenceVersion = {
  id: string
  version_no: number
  filename: string
  content_type: string
  size_bytes: number
  sha256: string
  note: string | null
  uploaded_by: string | null
  uploaded_by_name: string | null
  uploaded_at: string
}

export type EvidenceHistoryEntry = {
  action: string
  actor_name: string | null
  before_status: string | null
  after_status: string | null
  detail: Record<string, unknown> | null
  created_at: string
}

export type EvidenceDetail = Evidence & { versions: EvidenceVersion[]; history: EvidenceHistoryEntry[] }

export type EvidenceCounts = {
  total: number
  pending_review: number
  verified: number
  rejected: number
  expired: number
  expiring: number
}

export type IqacMe = {
  can_upload: boolean
  can_review: boolean
  can_manage_framework: boolean
  can_manage_plan: boolean
  can_approve_plan: boolean
  can_manage_cqi: boolean
  can_manage_surveys: boolean
  department_id: string | null
  document_types: string[]
}

export type Department = {
  id: string
  name: string
  short_name: string
  faculty_id: string | null
  faculty_name: string | null
  faculty_short_name: string | null
}

export type EvidenceFilters = {
  status?: EvidenceStatus
  department_id?: string
  criterion_id?: string
  document_type?: string
  expiry?: ExpiryState
  q?: string
}

export type EvidenceUpload = {
  file: File
  title: string
  document_type: string
  description?: string
  department_id?: string
  academic_year?: string
  valid_until?: string
  criterion_ids?: string[]
}

const json = async <T>(path: string, init?: RequestInit): Promise<T> => {
  const response = await apiFetch(`${API}${path}`, init)
  return response.json() as Promise<T>
}

const send = <T>(path: string, method: string, body?: unknown) =>
  json<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  })

const query = (params: Record<string, string | undefined>) => {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value) search.set(key, value)
  const text = search.toString()
  return text ? `?${text}` : ""
}

// ── Work plan ────────────────────────────────────────────────────────────────

export type PlanStatus = "DRAFT" | "APPROVED" | "CLOSED"
export type ActivityStatus = "PLANNED" | "IN_PROGRESS" | "DONE" | "CANCELLED"

export type Activity = {
  id: string
  plan_id: string
  title: string
  description: string | null
  department_id: string | null
  department_name: string | null
  owner_user_id: string | null
  owner_name: string | null
  start_date: string | null
  due_date: string
  status: ActivityStatus
  overdue: boolean
  progress_note: string | null
  completed_at: string | null
  criteria: LinkedCriterion[]
  evidence: { id: string; title: string; status: EvidenceStatus }[]
  can_update: boolean
  can_edit: boolean
  created_at: string
  updated_at: string
}

export type ActivityDetail = Activity & { history: EvidenceHistoryEntry[] }

export type PlanCounts = {
  total: number
  planned: number
  in_progress: number
  done: number
  cancelled: number
  overdue: number
  progress_pct: number
}

export type PlanSummary = {
  id: string
  title: string
  academic_year: string
  description: string | null
  status: PlanStatus
  approved_by_name: string | null
  approved_at: string | null
  counts: PlanCounts
  created_at: string
}

export type PlanDetail = PlanSummary & { activities: Activity[]; can_manage: boolean; can_approve: boolean }

export type Person = {
  id: string
  name: string
  email: string
  department_id: string | null
  department_name: string | null
}

export type ActivityInput = {
  title: string
  description?: string | null
  department_id?: string | null
  owner_user_id?: string | null
  start_date?: string | null
  due_date: string
  criterion_ids: string[]
}

export type PlanFilters = { status?: ActivityStatus; department_id?: string; mine?: boolean; overdue?: boolean }

// ── CQI register and meetings ────────────────────────────────────────────────

export type CqiSource = "ATTAINMENT_GAP" | "MEETING" | "SURVEY" | "AUDIT" | "EXTERNAL_REVIEW" | "OTHER"
export type CqiStatus = "IDENTIFIED" | "PLANNED" | "IMPLEMENTED" | "CLOSED" | "DROPPED"
export type MeetingType = "IQAC_COMMITTEE" | "QA_REVIEW" | "SELF_ASSESSMENT" | "STAKEHOLDER" | "OTHER"

export type PoGapRef = {
  id: string
  program_name: string
  term_name: string
  po_code: string
  po_title: string | null
  attainment_pct: number
  threshold_pct: number
  status: string
}

export type AttainmentCheck = {
  term_name: string | null
  attainment_pct: number
  target_pct: number
  baseline_pct: number | null
  verdict: "MET" | "IMPROVED" | "NOT_IMPROVED"
  checked_at: string
}

export type CqiItem = {
  id: string
  number: number
  ref: string
  title: string
  description: string | null
  source: CqiSource
  po_gap: PoGapRef | null
  attainment_check: AttainmentCheck | null
  meeting_id: string | null
  meeting_title: string | null
  department_id: string | null
  department_name: string | null
  owner_user_id: string | null
  owner_name: string | null
  due_date: string | null
  overdue: boolean
  root_cause: string | null
  action_plan: string | null
  status: CqiStatus
  cycle: number
  implementation_note: string | null
  effectiveness: "EFFECTIVE" | "NOT_EFFECTIVE" | null
  review_note: string | null
  reviewed_by_name: string | null
  reviewed_at: string | null
  closed_at: string | null
  criteria: LinkedCriterion[]
  evidence: { id: string; title: string; status: EvidenceStatus }[]
  /** Write the root cause and action, attach evidence, report it done. */
  can_work: boolean
  /** Edit, review effectiveness, drop. */
  can_manage: boolean
  created_at: string
  updated_at: string
}

export type CqiItemDetail = CqiItem & { history: EvidenceHistoryEntry[] }

export type CqiCounts = {
  total: number
  identified: number
  planned: number
  implemented: number
  closed: number
  dropped: number
  overdue: number
  effective: number
  not_effective_reviews: number
}

export type CqiItemInput = {
  title: string
  description?: string | null
  source?: CqiSource
  po_gap_id?: string | null
  department_id?: string | null
  owner_user_id?: string | null
  due_date?: string | null
  criterion_ids: string[]
}

export type CqiFilters = {
  status?: CqiStatus
  source?: CqiSource
  department_id?: string
  mine?: boolean
  overdue?: boolean
}

export type MeetingSummary = {
  id: string
  title: string
  meeting_type: MeetingType
  held_on: string
  location: string | null
  status: "SCHEDULED" | "FINALIZED"
  attendees: number
  decisions: number
  open_decisions: number
}

export type MeetingDetail = MeetingSummary & {
  agenda: string | null
  minutes: string | null
  attendee_list: { id: string; name: string }[]
  guests: string | null
  minutes_document_id: string | null
  finalized_by_name: string | null
  finalized_at: string | null
  decision_items: CqiItem[]
  can_manage: boolean
}

export type MeetingInput = {
  title: string
  meeting_type: MeetingType
  held_on: string
  location?: string | null
  agenda?: string | null
  minutes?: string | null
  attendee_user_ids: string[]
  guests?: string | null
}

export const CQI_SOURCE_LABELS: Record<CqiSource, string> = {
  ATTAINMENT_GAP: "Attainment gap",
  MEETING: "Meeting decision",
  SURVEY: "Survey",
  AUDIT: "Internal audit",
  EXTERNAL_REVIEW: "External review",
  OTHER: "Other",
}

export const MEETING_TYPE_LABELS: Record<MeetingType, string> = {
  IQAC_COMMITTEE: "IQAC committee",
  QA_REVIEW: "Quality review",
  SELF_ASSESSMENT: "Self-assessment committee",
  STAKEHOLDER: "Stakeholder consultation",
  OTHER: "Other",
}

// ── Dashboard and annual report ──────────────────────────────────────────────

export type ScoreComponent = { key: string; label: string; value: number | null; weight: number; detail: string }

export type AttentionItem = {
  kind: string
  severity: "high" | "medium" | "low"
  title: string
  detail: string | null
  href: string
}

export type DepartmentQuality = {
  id: string
  name: string
  verified_documents: number
  pending_documents: number
  open_activities: number
  overdue_activities: number
  open_cqi: number
  overdue_cqi: number
}

export type MeetingRef = { id: string; title: string; held_on: string; status: string }

export type IqacDashboard = {
  academic_year: string
  score: { value: number | null; components: ScoreComponent[] }
  framework: FrameworkSummary | null
  standards: { code: string; title: string; met: number; total: number }[]
  evidence: EvidenceCounts
  plan: PlanSummary | null
  cqi: CqiCounts
  last_meeting: MeetingRef | null
  next_meeting: MeetingRef | null
  meetings_this_year: number
  attention: AttentionItem[]
  departments: DepartmentQuality[]
}

// ── Surveys ──────────────────────────────────────────────────────────────────

export type SurveyAudience = "STUDENT" | "ALUMNI" | "EMPLOYER" | "FACULTY" | "PARENT" | "OTHER"
export type SurveyStatus = "DRAFT" | "OPEN" | "CLOSED"
export type QuestionKind = "RATING" | "CHOICE" | "TEXT"

export type QuestionInput = { text: string; kind: QuestionKind; options: string[]; required: boolean }
export type SurveyQuestion = QuestionInput & { id: string; order_index: number }

export type SurveyTemplate = {
  key: string
  title: string
  audience: SurveyAudience
  description: string
  questions: QuestionInput[]
}

export type SurveySummary = {
  id: string
  title: string
  description: string | null
  audience: SurveyAudience
  academic_year: string
  department_id: string | null
  department_name: string | null
  status: SurveyStatus
  public_token: string
  closes_on: string | null
  opened_at: string | null
  closed_at: string | null
  responses: number
  mean_rating: number | null
  results_document_id: string | null
  created_at: string
}

export type SurveyDetail = SurveySummary & { questions: SurveyQuestion[]; can_manage: boolean }

export type QuestionResult = {
  id: string
  text: string
  kind: QuestionKind
  answered: number
  mean: number | null
  distribution: number[]
  options: string[]
  comments: string[]
}

export type SurveyResults = { survey: SurveySummary; questions: QuestionResult[]; by_day: [string, number][] }

export type SurveyInput = {
  title: string
  description?: string | null
  audience: SurveyAudience
  academic_year: string
  department_id?: string | null
  closes_on?: string | null
  template?: string | null
  questions?: QuestionInput[]
}

export type PublicSurvey = {
  title: string
  description: string | null
  organization: string
  audience: SurveyAudience
  open: boolean
  questions: (QuestionInput & { id: string })[]
}

export const AUDIENCE_LABELS: Record<SurveyAudience, string> = {
  STUDENT: "Students",
  ALUMNI: "Alumni",
  EMPLOYER: "Employers",
  FACULTY: "Faculty",
  PARENT: "Parents and guardians",
  OTHER: "Other stakeholders",
}

export const RATING_SCALE = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]

export const surveyLink = (token: string) =>
  `${typeof window === "undefined" ? "" : window.location.origin}/survey/${token}`

/** The public survey: no login, so plain fetch rather than the authenticated client. */
export const publicSurveyApi = {
  get: async (token: string): Promise<PublicSurvey> => {
    const response = await fetch(`${PUBLIC_API_URL}/api/v1/public/surveys/${encodeURIComponent(token)}`)
    if (!response.ok) throw new Error(response.status === 404 ? "not-found" : "failed")
    return response.json()
  },
  submit: async (token: string, answers: Record<string, number | string>, clientToken: string) => {
    const response = await fetch(`${PUBLIC_API_URL}/api/v1/public/surveys/${encodeURIComponent(token)}/responses`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers, client_token: clientToken }),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(typeof body.detail === "string" ? body.detail : "Your answers couldn't be sent. Try again.")
    }
  },
}

export const DOCUMENT_TYPE_LABELS: Record<string, string> = {
  POLICY: "Policy",
  PLAN: "Plan",
  MINUTES: "Minutes",
  NOTICE: "Notice",
  REPORT: "Report",
  RECORD: "Record",
  SURVEY: "Survey",
  CERTIFICATE: "Certificate",
  OTHER: "Other",
}

export const iqacApi = {
  me: () => json<IqacMe>("/me"),
  departments: () => json<Department[]>("/departments"),

  frameworks: (departmentId?: string) =>
    json<FrameworkSummary[]>(`/frameworks${query({ department_id: departmentId })}`),
  framework: (id: string, departmentId?: string) =>
    json<FrameworkDetail>(`/frameworks/${id}${query({ department_id: departmentId })}`),
  installBac: () => send<FrameworkDetail>("/frameworks/bac", "POST"),
  installBaete: () => send<FrameworkDetail>("/frameworks/baete", "POST"),
  updateCriterion: (
    id: string,
    body: Partial<Pick<IqacCriterion, "code" | "title" | "guidance" | "min_evidence">>,
  ) => send<FrameworkDetail>(`/criteria/${id}`, "PATCH", body),
  addCriterion: (standardId: string, body: { code: string; title: string; guidance?: string }) =>
    send<FrameworkDetail>(`/standards/${standardId}/criteria`, "POST", body),
  deleteCriterion: (id: string) => send<FrameworkDetail>(`/criteria/${id}`, "DELETE"),

  evidence: (filters: EvidenceFilters = {}) => json<Evidence[]>(`/evidence${query(filters)}`),
  counts: (departmentId?: string) => json<EvidenceCounts>(`/evidence/counts${query({ department_id: departmentId })}`),
  detail: (id: string) => json<EvidenceDetail>(`/evidence/${id}`),
  upload: (input: EvidenceUpload) => {
    const form = new FormData()
    form.append("file", input.file)
    form.append("title", input.title)
    form.append("document_type", input.document_type)
    if (input.description) form.append("description", input.description)
    if (input.department_id) form.append("department_id", input.department_id)
    if (input.academic_year) form.append("academic_year", input.academic_year)
    if (input.valid_until) form.append("valid_until", input.valid_until)
    if (input.criterion_ids?.length) form.append("criterion_ids", input.criterion_ids.join(","))
    return json<EvidenceDetail>("/evidence", { method: "POST", body: form })
  },
  addVersion: (id: string, file: File, note?: string) => {
    const form = new FormData()
    form.append("file", file)
    if (note) form.append("note", note)
    return json<EvidenceDetail>(`/evidence/${id}/versions`, { method: "POST", body: form })
  },
  update: (
    id: string,
    body: Partial<{
      title: string
      description: string | null
      document_type: string
      department_id: string | null
      academic_year: string | null
      valid_until: string | null
    }>,
  ) => send<EvidenceDetail>(`/evidence/${id}`, "PATCH", body),
  setCriteria: (id: string, criterionIds: string[]) =>
    send<EvidenceDetail>(`/evidence/${id}/criteria`, "PUT", { criterion_ids: criterionIds }),
  verify: (id: string, note?: string) =>
    send<EvidenceDetail>(`/evidence/${id}/verify`, "POST", { note: note || null }),
  reject: (id: string, reason: string) =>
    send<EvidenceDetail>(`/evidence/${id}/reject`, "POST", { reason }),
  archive: async (id: string) => {
    await apiFetch(`${API}/evidence/${id}`, { method: "DELETE" })
  },
  people: () => json<Person[]>("/people"),
  plans: () => json<PlanSummary[]>("/plans"),
  plan: (id: string, filters: PlanFilters = {}) =>
    json<PlanDetail>(`/plans/${id}${query({
      status: filters.status,
      department_id: filters.department_id,
      mine: filters.mine ? "true" : undefined,
      overdue: filters.overdue ? "true" : undefined,
    })}`),
  createPlan: (body: { title: string; academic_year: string; description?: string }) =>
    send<PlanDetail>("/plans", "POST", body),
  approvePlan: (id: string) => send<PlanDetail>(`/plans/${id}/approve`, "POST"),
  closePlan: (id: string) => send<PlanDetail>(`/plans/${id}/close`, "POST"),
  suggest: (planId: string, frameworkId: string, dueDate: string) =>
    send<{ created: number; plan: PlanDetail }>(`/plans/${planId}/suggest`, "POST", {
      framework_id: frameworkId,
      due_date: dueDate,
    }),
  addActivity: (planId: string, body: ActivityInput) =>
    send<ActivityDetail>(`/plans/${planId}/activities`, "POST", body),
  activity: (id: string) => json<ActivityDetail>(`/activities/${id}`),
  updateActivity: (id: string, body: Partial<ActivityInput>) =>
    send<ActivityDetail>(`/activities/${id}`, "PATCH", body),
  deleteActivity: async (id: string) => {
    await apiFetch(`${API}/activities/${id}`, { method: "DELETE" })
  },
  progress: (id: string, status: ActivityStatus, note?: string) =>
    send<ActivityDetail>(`/activities/${id}/progress`, "POST", { status, note: note || null }),
  setActivityEvidence: (id: string, documentIds: string[]) =>
    send<ActivityDetail>(`/activities/${id}/evidence`, "PUT", { document_ids: documentIds }),
  criterionActivities: (criterionId: string) => json<Activity[]>(`/criteria/${criterionId}/activities`),

  cqiItems: (filters: CqiFilters = {}) =>
    json<CqiItem[]>(`/cqi${query({
      status: filters.status,
      source: filters.source,
      department_id: filters.department_id,
      mine: filters.mine ? "true" : undefined,
      overdue: filters.overdue ? "true" : undefined,
    })}`),
  cqiCounts: (departmentId?: string) => json<CqiCounts>(`/cqi/counts${query({ department_id: departmentId })}`),
  gapCandidates: () => json<PoGapRef[]>("/cqi/gap-candidates"),
  cqiItem: (id: string) => json<CqiItemDetail>(`/cqi/${id}`),
  raiseCqi: (body: CqiItemInput) => send<CqiItemDetail>("/cqi", "POST", body),
  updateCqi: (id: string, body: Partial<CqiItemInput>) => send<CqiItemDetail>(`/cqi/${id}`, "PATCH", body),
  planCqi: (id: string, body: { root_cause: string; action_plan: string; due_date?: string | null }) =>
    send<CqiItemDetail>(`/cqi/${id}/plan`, "POST", body),
  setCqiEvidence: (id: string, documentIds: string[]) =>
    send<CqiItemDetail>(`/cqi/${id}/evidence`, "PUT", { document_ids: documentIds }),
  cqiImplemented: (id: string, note?: string) =>
    send<CqiItemDetail>(`/cqi/${id}/implemented`, "POST", { note: note || null }),
  reviewCqi: (id: string, effective: boolean, note: string) =>
    send<CqiItemDetail>(`/cqi/${id}/review`, "POST", { effective, note }),
  dropCqi: (id: string, reason: string) => send<CqiItemDetail>(`/cqi/${id}/drop`, "POST", { reason }),

  meetings: () => json<MeetingSummary[]>("/meetings"),
  meeting: (id: string) => json<MeetingDetail>(`/meetings/${id}`),
  createMeeting: (body: MeetingInput) => send<MeetingDetail>("/meetings", "POST", body),
  updateMeeting: (id: string, body: Partial<MeetingInput>) => send<MeetingDetail>(`/meetings/${id}`, "PATCH", body),
  addDecision: (id: string, body: CqiItemInput) => send<MeetingDetail>(`/meetings/${id}/decisions`, "POST", body),
  finalizeMeeting: (id: string, fileAsEvidence: boolean, criterionIds: string[]) =>
    send<MeetingDetail>(`/meetings/${id}/finalize`, "POST", {
      file_as_evidence: fileAsEvidence,
      criterion_ids: criterionIds,
    }),

  dashboard: () => json<IqacDashboard>("/dashboard"),
  downloadAnnualReport: async (academicYear: string) => {
    const response = await apiFetch(`${API}/reports/annual${query({ academic_year: academicYear })}`)
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `aqar-${academicYear}.pdf`
    a.click()
    URL.revokeObjectURL(url)
  },
  fileAnnualReport: (academicYear: string, criterionIds: string[]) =>
    send<EvidenceDetail>("/reports/annual/file", "POST", { academic_year: academicYear, criterion_ids: criterionIds }),
  checkAttainment: () => send<{ changed: number }>("/cqi/check-attainment", "POST"),

  surveyTemplates: () => json<SurveyTemplate[]>("/survey-templates"),
  surveys: () => json<SurveySummary[]>("/surveys"),
  survey: (id: string) => json<SurveyDetail>(`/surveys/${id}`),
  createSurvey: (body: SurveyInput) => send<SurveyDetail>("/surveys", "POST", body),
  updateSurvey: (id: string, body: Partial<SurveyInput>) => send<SurveyDetail>(`/surveys/${id}`, "PATCH", body),
  deleteSurvey: async (id: string) => {
    await apiFetch(`${API}/surveys/${id}`, { method: "DELETE" })
  },
  openSurvey: (id: string) => send<SurveyDetail>(`/surveys/${id}/open`, "POST"),
  closeSurvey: (id: string) => send<SurveyDetail>(`/surveys/${id}/close`, "POST"),
  surveyResults: (id: string) => json<SurveyResults>(`/surveys/${id}/results`),
  fileSurveyResults: (id: string, criterionIds: string[]) =>
    send<EvidenceDetail>(`/surveys/${id}/file`, "POST", { criterion_ids: criterionIds }),

  download: async (id: string, versionId?: string) => {
    const link = await json<{ url: string; filename: string }>(
      `/evidence/${id}/download${query({ version_id: versionId })}`,
    )
    window.open(link.url, "_blank", "noopener,noreferrer")
  },
}
