import { apiFetch, PUBLIC_API_URL } from "@/lib/api/client"

/** Which sections an FYDP marks upload is for: a whole course in a semester, or one section. */
export type FydpUploadScope =
  | { courseId: string; termId: string }
  | { sectionOfferingId: string }

/** An FYDP course to upload marks for, with each CO's full marks (set on the course). */
export type FydpCourse = {
  id: string
  code: string
  title: string
  co_marks: { code: string; max_marks: string }[]
  /** Semesters with sections the uploader can mark. */
  terms: number
}

export type FydpImportTerm = { id: string; name: string; status: string; sections: number }

export type FydpImportColumn = {
  code: string
  header: string
  file_full_marks: string | null
  full_marks: string | null
}

export type FydpImportSection = {
  section_offering_id: string
  section_name: string
  enrolled: number
  in_file: number
  marks_to_save: number
  editable: boolean
  reason: string | null
}

export type FydpImportRow = {
  sheet: string
  row: number
  student_id: string
  name: string | null
  section_name: string | null
  /** By CO code: the mark, "A" for absent, "" for an empty cell. */
  marks: Record<string, string>
  status: "ok" | "skipped" | "unknown"
  note: string | null
}

export type FydpImportPreview = {
  course_code: string
  course_title: string
  term_name: string
  columns: FydpImportColumn[]
  sections: FydpImportSection[]
  rows: FydpImportRow[]
  errors: string[]
  warnings: string[]
  missing_students: string[]
  sheets_read: string[]
  ignored_headers: string[]
  sets_up_columns: boolean
  marks_to_save: number
  students_to_update: number
  can_import: boolean
}

export type FydpImportResult = {
  marks_saved: number
  students: number
  sections: string[]
  set_up_columns: boolean
}

const API = `${PUBLIC_API_URL}/api/v1/fydp-marks`

function query(scope: FydpUploadScope): string {
  const params: Record<string, string> =
    "sectionOfferingId" in scope
      ? { section_offering_id: scope.sectionOfferingId }
      : { course_id: scope.courseId, academic_term_id: scope.termId }
  return new URLSearchParams(params).toString()
}

async function send<T>(step: "preview" | "import", scope: FydpUploadScope, file: File): Promise<T> {
  const form = new FormData()
  form.append("file", file)
  const response = await apiFetch(`${API}/${step}?${query(scope)}`, {
    method: "POST",
    body: form,
    timeoutMs: 60_000,
  } as RequestInit)
  return response.json() as Promise<T>
}

export const fydpMarksApi = {
  courses: async (): Promise<FydpCourse[]> => (await apiFetch(`${API}/courses`)).json(),

  terms: async (courseId: string): Promise<FydpImportTerm[]> =>
    (await apiFetch(`${API}/terms?course_id=${courseId}`)).json(),

  /** Downloads the template (students and CO columns, saved marks filled in). */
  downloadTemplate: async (scope: FydpUploadScope): Promise<void> => {
    const response = await apiFetch(`${API}/template?${query(scope)}`)
    const disposition = response.headers.get("Content-Disposition") ?? ""
    const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "FYDP_marks.xlsx"
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement("a")
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  },

  preview: (scope: FydpUploadScope, file: File) => send<FydpImportPreview>("preview", scope, file),
  importMarks: (scope: FydpUploadScope, file: File) => send<FydpImportResult>("import", scope, file),
}
