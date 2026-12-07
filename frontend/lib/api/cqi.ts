import { apiFetch, PUBLIC_API_URL } from "@/lib/api/client"

export type GapStatus = "OPEN" | "ADDRESSED" | "CLOSED" | "WAIVED"

export type GapPlanInfo = {
  plan_id: string
  made_at: string
  /** Actions the section's latest improvement plan proposes for this CO. */
  co_interventions: number
  co_accepted: number
}

export type COGap = {
  id: string
  section_offering_id: string
  course_outcome_id: string
  /** Share of students who reached the threshold on this CO. */
  attainment_pct: string
  average_score_pct: string
  threshold_pct: string
  students_above_threshold: number
  total_students: number
  status: GapStatus
  detected_at: string
  resolved_at: string | null
  waiver_reason: string | null
  waived_by_name: string | null
  course_id: string | null
  course_code: string | null
  course_title: string | null
  section_name: string | null
  batch_name: string | null
  academic_term_id: string | null
  term_name: string | null
  program_id: string | null
  program_acronym: string | null
  co_code: string | null
  co_statement: string | null
  teachers: string[]
  plan: GapPlanInfo | null
}

export type POGap = {
  id: string
  program_id: string
  academic_term_id: string
  program_outcome_id: string
  /** Mean of the PO's attainment over every section that measured it this term. */
  aggregate_attainment_pct: string
  threshold_pct: string
  contributing_offering_count: number
  attained_offering_count: number
  status: GapStatus
  detected_at: string
  resolved_at: string | null
  waiver_reason: string | null
  waived_by_name: string | null
  program_acronym: string | null
  term_name: string | null
  po_code: string | null
  po_statement: string | null
}

export type POGapSection = {
  section_offering_id: string
  course_code: string
  course_title: string
  section_name: string
  batch_name: string
  attainment_pct: string
  students_above_threshold: number
  total_students: number
  is_attained: boolean
  open_co_gaps: number
}

export type CQIFilters = {
  programs: { id: string; acronym: string; title: string }[]
  /** Newest first. */
  terms: { id: string; name: string; start_date: string }[]
  can_waive: boolean
}

export type GapKind = "co" | "po"

const API = `${PUBLIC_API_URL}/api/v1/cqi`

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`${API}${path}`, init)
  return response.json() as Promise<T>
}

function query(params: Record<string, string | null | undefined>) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value) search.set(key, value)
  const text = search.toString()
  return text ? `?${text}` : ""
}

export const cqiApi = {
  filters: () => call<CQIFilters>("/filters"),
  coGaps: (programId: string | null, termId: string | null) =>
    call<COGap[]>(`/gaps/co${query({ program_id: programId, academic_term_id: termId })}`),
  poGaps: (programId: string | null, termId: string | null) =>
    call<POGap[]>(`/gaps/po${query({ program_id: programId, academic_term_id: termId })}`),
  poGapSections: (gapId: string) => call<POGapSection[]>(`/gaps/po/${gapId}/sections`),
  waive: (kind: GapKind, gapId: string, reason: string) =>
    call<COGap | POGap>(`/gaps/${kind}/${gapId}/waive`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    }),
  reopen: (kind: GapKind, gapId: string) =>
    call<COGap | POGap>(`/gaps/${kind}/${gapId}/reopen`, { method: "POST" }),
}
