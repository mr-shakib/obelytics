import { apiFetch, PUBLIC_API_URL } from "@/lib/api/client"
import type { FrameworkDetail } from "@/lib/api/iqac"

const API = `${PUBLIC_API_URL}/api/v1/iqac`

/** The id the API gives the group of departments that have no faculty yet. */
export const UNASSIGNED_FACULTY = "unassigned"

/** How far a department (or a faculty, summed over its departments) is through one body's criteria. */
export type Readiness = { readiness_pct: number; met: number; criteria: number }

export type ProgramRef = {
  id: string
  acronym: string
  title: string
  /** An engineering program, accredited by BAETE. */
  engineering: boolean
}

export type FacultySummary = {
  /** A faculty's id, or "unassigned" for the departments without a faculty. */
  id: string
  name: string
  short_name: string
  departments: number
  programs: number
  engineering_programs: number
  bac: Readiness | null
  /** Null when no department of the faculty runs an engineering program, or BAETE isn't installed. */
  baete: Readiness | null
}

export type DepartmentSummary = {
  id: string
  name: string
  short_name: string
  programs: ProgramRef[]
  bac: Readiness | null
  baete: Readiness | null
  pending_documents: number
  open_cqi: number
}

export type FacultyDetail = FacultySummary & { description: string | null; department_list: DepartmentSummary[] }

export type PoAttainment = {
  code: string
  title: string
  /** Share of students who attained the PO in the latest published term; null before any result. */
  attainment_pct: number | null
  target_pct: number
}

export type ProgramOutcomes = ProgramRef & { term: string | null; outcomes: PoAttainment[] }

export type DepartmentAccreditation = {
  department: { id: string; name: string; short_name: string }
  faculty: { id: string; name: string; short_name: string }
  /** Null until the framework is installed. */
  bac: FrameworkDetail | null
  baete: FrameworkDetail | null
  /** The department's engineering programs and their PO attainment, for BAETE. */
  programs: ProgramOutcomes[]
}

const json = async <T>(path: string): Promise<T> => {
  const response = await apiFetch(`${API}${path}`)
  return response.json() as Promise<T>
}

export const iqacStructureApi = {
  faculties: () => json<FacultySummary[]>("/faculties"),
  faculty: (id: string) => json<FacultyDetail>(`/faculties/${id}`),
  department: (id: string) => json<DepartmentAccreditation>(`/departments/${id}/accreditation`),
}

export const structureKeys = {
  faculties: ["iqac", "faculties"] as const,
  faculty: (id: string) => ["iqac", "faculty", id] as const,
  department: (id: string) => ["iqac", "department-accreditation", id] as const,
}
