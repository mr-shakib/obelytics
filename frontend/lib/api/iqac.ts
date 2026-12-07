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
  department_id: string | null
  document_types: string[]
}

export type Department = { id: string; name: string; short_name: string }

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
  updateCriterion: (
    id: string,
    body: Partial<Pick<IqacCriterion, "code" | "title" | "guidance" | "min_evidence">>,
  ) => send<FrameworkDetail>(`/criteria/${id}`, "PATCH", body),
  addCriterion: (standardId: string, body: { code: string; title: string; guidance?: string }) =>
    send<FrameworkDetail>(`/standards/${standardId}/criteria`, "POST", body),
  deleteCriterion: (id: string) => send<FrameworkDetail>(`/criteria/${id}`, "DELETE"),

  evidence: (filters: EvidenceFilters = {}) => json<Evidence[]>(`/evidence${query(filters)}`),
  counts: () => json<EvidenceCounts>("/evidence/counts"),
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

  download: async (id: string, versionId?: string) => {
    const link = await json<{ url: string; filename: string }>(
      `/evidence/${id}/download${query({ version_id: versionId })}`,
    )
    window.open(link.url, "_blank", "noopener,noreferrer")
  },
}
