import { apiFetch, PUBLIC_API_URL } from "@/lib/api/client"

export type Phase = "TITLE_DEFENSE" | "PHASE_I" | "PHASE_II"
export type Checkpoint = "PROPOSAL" | "TITLE_DEFENSE" | "PHASE_I" | "PRE_DEFENSE" | "FINAL_DEFENSE"
export type Stage = Checkpoint | "COMPLETED" | "WITHDRAWN"
export type Outcome = "OPEN" | "APPROVED" | "REVISION" | "MAKE_UP" | "NEXT_TERM" | "CANCELLED"
export type EvaluatorRole = "SUPERVISOR" | "EXAMINER"
export type BoardRole = "CHAIR" | "INTERNAL_EVALUATOR" | "EXTERNAL_EXAMINER"
export type BoardCheckpoint = Exclude<Checkpoint, "PROPOSAL">

export const CHECKPOINTS: Checkpoint[] = ["PROPOSAL", "TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE"]
export const BOARD_CHECKPOINTS: BoardCheckpoint[] = ["TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE"]

export const CHECKPOINT_LABEL: Record<Checkpoint, string> = {
  PROPOSAL: "Proposal",
  TITLE_DEFENSE: "Title Defense",
  PHASE_I: "Phase-I",
  PRE_DEFENSE: "Pre-Defense",
  FINAL_DEFENSE: "Final Defense",
}
export const STAGE_LABEL: Record<Stage, string> = {
  ...CHECKPOINT_LABEL,
  COMPLETED: "Completed",
  WITHDRAWN: "Withdrawn",
}
export const PHASE_LABEL: Record<Phase, string> = {
  TITLE_DEFENSE: "Title Defense",
  PHASE_I: "Phase-I",
  PHASE_II: "Phase-II",
}
export const OUTCOME_LABEL: Record<Outcome, string> = {
  OPEN: "In progress",
  APPROVED: "Approved",
  REVISION: "Revision",
  MAKE_UP: "Make-up",
  NEXT_TERM: "Next term",
  CANCELLED: "Cancelled",
}
export const BOARD_ROLE_LABEL: Record<BoardRole, string> = {
  CHAIR: "Chair",
  INTERNAL_EVALUATOR: "Internal evaluator",
  EXTERNAL_EXAMINER: "External examiner",
}

// ── Policy ────────────────────────────────────────────────────────────────────

export type CORule = {
  co: string
  po: string
  marks: string
  domain: string
  knowledge: string[]
  complex_problems: string[]
  complex_problems_note: string | null
  complex_activities: string[]
  assessment_tool: string
}
export type DeliverableRule = { code: string; name: string; due: Checkpoint; items: string[] }
export type PhaseRule = {
  code: Phase
  name: string
  level_term: string
  supervisor_marks: string
  examiner_marks: string
  examiner_kind: "INTERNAL" | "EXTERNAL"
  min_meetings: number
  max_meetings: number | null
  monitoring_checklist: string[]
  deliverables: DeliverableRule[]
  cos: CORule[]
}
export type CheckpointRule = {
  code: Checkpoint
  name: string
  phase: Phase
  marks_bearing: boolean
  requires_board: boolean
  requires_supervisor_recommendation: boolean
  on_fail: "REVISION" | "MAKE_UP" | "NEXT_TERM"
}
export type Policy = {
  id: string
  version: string
  title: string
  effective_date: string | null
  is_active: boolean
  rules: {
    pass_threshold_pct: string
    plagiarism_max_pct: string
    ai_content_max_pct: string
    readiness_checklist: string[]
    phases: PhaseRule[]
    checkpoints: CheckpointRule[]
  }
  phases: { code: Phase; name: string; total_marks: string; pass_mark: string }[]
}

// ── People and groups ─────────────────────────────────────────────────────────

export type PersonRef = { id: string; full_name: string | null; email?: string | null; designation?: string | null }
export type StudentRef = { id: string; student_id_number: string; full_name: string; in_group_code: string | null }
export type ProgramRef = { id: string; title: string; acronym: string }
export type TermRef = { id: string; name: string; status: string }
export type FYDPCourseRef = {
  curriculum_id: string
  curriculum_name: string
  course_id: string
  course_code: string
  course_title: string
  co_count: number
}
export type FYDPOfferingRef = {
  id: string
  label: string
  course_id: string
  curriculum_id: string
  academic_term_id: string
  enrolled: number
  result_status: string | null
}

export type GroupSummary = {
  id: string
  code: string
  title: string
  program_id: string
  stage: Stage
  supervisor: PersonRef | null
  member_count: number
  current_attempt_id: string | null
  current_attempt_no: number | null
  current_term_id: string | null
  blocker_count: number | null
  updated_at: string
}

export type Attempt = {
  id: string
  group_id: string
  checkpoint: Checkpoint
  attempt_no: number
  academic_term_id: string | null
  section_offering_id: string | null
  board_id: string | null
  outcome: Outcome
  supervisor_recommended_at: string | null
  decision_note: string | null
  decided_by_user_id: string | null
  decided_at: string | null
  created_at: string
}

export type Deliverable = {
  id: string
  phase: Phase
  code: string
  url: string
  note: string | null
  status: "SUBMITTED" | "ACCEPTED" | "RETURNED"
  submitted_at: string
  reviewed_at: string | null
  review_comment: string | null
}

export type Meeting = {
  id: string
  phase: Phase
  met_on: string
  checklist: { item: string; done: boolean }[]
  notes: string | null
  created_at: string
}

export type ResearchOutput = {
  id: string
  kind: "JOURNAL" | "CONFERENCE" | "OTHER"
  title: string
  venue: string | null
  status: "PLANNED" | "SUBMITTED" | "ACCEPTED" | "PUBLISHED" | "REJECTED"
  url: string | null
  year: number | null
}

export type Gate = {
  checkpoint: Checkpoint
  passed: boolean
  blockers: string[]
  total_marks: string | null
  pass_mark: string | null
  students: { student_id: string; total: string; complete: boolean; passed: boolean }[]
}

export type PhaseMarks = {
  phase: Phase
  attempt_id: string
  outcome: Outcome
  student_id: string
  supervisor_total: string
  examiner_total: string
  total: string
  total_marks: string
}

export type GroupDetail = {
  id: string
  code: string
  title: string
  problem_statement: string | null
  program_id: string
  batch_id: string | null
  policy_id: string
  policy_version: string
  stage: Stage
  supervisor: PersonRef | null
  co_supervisor: PersonRef | null
  members: { student_id: string; student_id_number: string; full_name: string; status: "ACTIVE" | "WITHDRAWN" }[]
  attempts: Attempt[]
  current_attempt_id: string | null
  gate: Gate | null
  deliverables: Deliverable[]
  meetings: Meeting[]
  research_outputs: ResearchOutput[]
  phase_marks: PhaseMarks[]
  can_manage: boolean
  is_supervisor: boolean
  created_at: string
  updated_at: string
}

export type MarksGrid = {
  attempt_id: string
  phase: Phase
  locked: boolean
  columns: { evaluator_role: EvaluatorRole; co_code: string; po_code: string; max_marks: string; can_edit: boolean }[]
  rows: {
    student_id: string
    student_id_number: string
    full_name: string
    marks: Record<string, string>
    supervisor_total: string
    examiner_total: string
    total: string
  }[]
  total_marks: string
  pass_mark: string
}

export type Readiness = {
  id: string
  attempt_id: string
  checklist: Record<string, boolean>
  plagiarism_pct: string | null
  ai_content_pct: string | null
  report_url: string | null
  updated_at: string
}

export type Board = {
  id: string
  program_id: string
  academic_term_id: string | null
  checkpoint: BoardCheckpoint
  name: string
  scheduled_at: string | null
  venue: string | null
  members: { user_id: string; member_role: BoardRole; full_name: string | null; email: string | null }[]
  attempts: { attempt_id: string; group_id: string; group_code: string; group_title: string; attempt_no: number; outcome: Outcome }[]
}

export type CompileReport = {
  section_offering_id: string
  assessments_written: number
  marksheet_columns_written: number
  students_compiled: number
  members_not_enrolled: StudentRef[]
  enrolled_without_fydp_marks: StudentRef[]
}

export type ApplyOutcomesReport = {
  cos_created: string[]
  cos_existing: string[]
  po_mappings: number
  po_kept: string[]
  bloom_levels: number
  knowledge_profiles: number
  complex_problems: number
  complex_activities: number
  missing_reference: string[]
}

// ── Calls ─────────────────────────────────────────────────────────────────────

const API = `${PUBLIC_API_URL}/api/v1/fydp`

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`${API}${path}`, init)
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

function send(method: string, body?: unknown): RequestInit {
  return body === undefined
    ? { method }
    : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
}

function query(params: Record<string, string | null | undefined>) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v)
  const s = q.toString()
  return s ? `?${s}` : ""
}

export const fydpApi = {
  policy: () => readJson<Policy>("/policy"),

  groups: (params: { program_id?: string | null; stage?: string | null; q?: string | null } = {}) =>
    readJson<GroupSummary[]>(`/groups${query(params)}`),
  group: (id: string) => readJson<GroupDetail>(`/groups/${id}`),
  createGroup: (body: {
    program_id: string
    title: string
    problem_statement?: string | null
    supervisor_user_id?: string | null
    co_supervisor_user_id?: string | null
    academic_term_id?: string | null
    student_ids: string[]
  }) => readJson<GroupDetail>("/groups", send("POST", body)),
  updateGroup: (id: string, body: Partial<{
    title: string
    problem_statement: string | null
    supervisor_user_id: string | null
    co_supervisor_user_id: string | null
  }>) => readJson<GroupDetail>(`/groups/${id}`, send("PATCH", body)),
  addMember: (id: string, studentId: string) =>
    readJson<GroupDetail>(`/groups/${id}/members`, send("POST", { student_id: studentId })),
  withdrawMember: (id: string, studentId: string) =>
    readJson<GroupDetail>(`/groups/${id}/members/${studentId}`, send("DELETE")),

  submitDeliverable: (groupId: string, body: { phase: Phase; code: string; url: string; note?: string | null }) =>
    readJson<Deliverable>(`/groups/${groupId}/deliverables`, send("PUT", body)),
  reviewDeliverable: (id: string, status: "ACCEPTED" | "RETURNED", comment?: string | null) =>
    readJson<Deliverable>(`/deliverables/${id}/review`, send("POST", { status, comment })),

  addMeeting: (groupId: string, body: { phase: Phase; met_on: string; checklist: { item: string; done: boolean }[]; notes?: string | null }) =>
    readJson<Meeting>(`/groups/${groupId}/meetings`, send("POST", body)),
  deleteMeeting: (id: string) => readJson<void>(`/meetings/${id}`, send("DELETE")),

  addResearchOutput: (groupId: string, body: Omit<ResearchOutput, "id">) =>
    readJson<ResearchOutput>(`/groups/${groupId}/research-outputs`, send("POST", body)),
  deleteResearchOutput: (id: string) => readJson<void>(`/research-outputs/${id}`, send("DELETE")),

  updateAttempt: (id: string, body: Partial<{ academic_term_id: string | null; section_offering_id: string | null; board_id: string | null }>) =>
    readJson<Attempt>(`/attempts/${id}`, send("PATCH", body)),
  recommend: (id: string) => readJson<Attempt>(`/attempts/${id}/recommend`, send("POST")),
  decide: (id: string, body: { decision: "APPROVE" | "REJECT"; note?: string | null; next_academic_term_id?: string | null }) =>
    readJson<{ attempt: Attempt; next_attempt: Attempt | null; stage: Stage }>(`/attempts/${id}/decide`, send("POST", body)),
  marks: (attemptId: string) => readJson<MarksGrid>(`/attempts/${attemptId}/marks`),
  saveMarks: (attemptId: string, entries: { student_id: string; evaluator_role: EvaluatorRole; co_code: string; marks: string }[]) =>
    readJson<MarksGrid>(`/attempts/${attemptId}/marks`, send("PUT", { entries })),
  readiness: (attemptId: string) => readJson<Readiness | null>(`/attempts/${attemptId}/readiness`),
  saveReadiness: (attemptId: string, body: { checklist: Record<string, boolean>; plagiarism_pct: string | null; ai_content_pct: string | null; report_url: string | null }) =>
    readJson<Readiness>(`/attempts/${attemptId}/readiness`, send("PUT", body)),

  boards: (params: { program_id?: string | null; checkpoint?: string | null } = {}) =>
    readJson<Board[]>(`/boards${query(params)}`),
  createBoard: (body: {
    program_id: string
    checkpoint: BoardCheckpoint
    name: string
    academic_term_id?: string | null
    scheduled_at?: string | null
    venue?: string | null
    members: { user_id: string; member_role: BoardRole }[]
  }) => readJson<Board>("/boards", send("POST", body)),
  setBoardMembers: (id: string, members: { user_id: string; member_role: BoardRole }[]) =>
    readJson<Board>(`/boards/${id}/members`, send("PUT", { members })),

  compile: (offeringId: string) => readJson<CompileReport>(`/offerings/${offeringId}/compile`, send("POST")),
  applyOutcomes: (curriculumId: string, courseId: string) =>
    readJson<ApplyOutcomesReport>("/apply-outcomes", send("POST", { curriculum_id: curriculumId, course_id: courseId })),

  lookupStaff: (q: string) => readJson<PersonRef[]>(`/lookup/staff${query({ q })}`),
  lookupStudents: (q: string, programId?: string | null) =>
    readJson<StudentRef[]>(`/lookup/students${query({ q, program_id: programId })}`),
  programs: () => readJson<ProgramRef[]>("/lookup/programs"),
  terms: () => readJson<TermRef[]>("/lookup/terms"),
  courses: () => readJson<FYDPCourseRef[]>("/lookup/courses"),
  offerings: (termId?: string | null) => readJson<FYDPOfferingRef[]>(`/lookup/offerings${query({ academic_term_id: termId })}`),

  myGroup: () => readJson<GroupDetail | null>("/me"),
  mySubmit: (body: { phase: Phase; code: string; url: string; note?: string | null }) =>
    readJson<Deliverable>("/me/deliverables", send("PUT", body)),
}

export function stageVariant(stage: Stage): "default" | "secondary" | "outline" | "destructive" {
  if (stage === "COMPLETED") return "default"
  if (stage === "WITHDRAWN") return "destructive"
  return "secondary"
}

export function outcomeVariant(outcome: Outcome): "default" | "secondary" | "outline" | "destructive" {
  if (outcome === "APPROVED") return "default"
  if (outcome === "OPEN") return "outline"
  if (outcome === "CANCELLED") return "secondary"
  return "destructive"
}
