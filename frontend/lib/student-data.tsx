"use client"

import { createContext, useContext } from "react"
import { useQuery } from "@tanstack/react-query"
import { apiClient, PUBLIC_API_URL } from "@/lib/api/client"
import { workforceApi } from "@/lib/api/workforce"

/**
 * Where the student pages (results, courses, curriculum, skills) read their data from.
 * Signed in, they read the student's own records; on the public result page
 * (/result/<student id>) the same pages read them by student ID, without a login.
 */
const StudentIdContext = createContext<string | null>(null)

export function PublicStudentProvider({ studentId, children }: { studentId: string; children: React.ReactNode }) {
  return <StudentIdContext.Provider value={studentId}>{children}</StudentIdContext.Provider>
}

/** The student ID when the pages are shown publicly; null when the student is signed in. */
export function usePublicStudentId() {
  return useContext(StudentIdContext)
}

export type StudentPage = "results" | "courses" | "curriculum" | "skills"

export class StudentNotFoundError extends Error {}

export function publicStudentUrl(page: StudentPage | "results/pdf", studentId: string) {
  const path = page === "results/pdf" ? "student-results/pdf" : `student-${page}`
  return `${PUBLIC_API_URL}/api/v1/public/${path}?uid=${encodeURIComponent(studentId)}`
}

async function fetchPublic<T>(page: StudentPage, studentId: string): Promise<T> {
  const res = await fetch(publicStudentUrl(page, studentId))
  if (res.status === 404) throw new StudentNotFoundError()
  if (!res.ok) throw new Error(`Request failed (${res.status})`)
  return (await res.json()) as T
}

const SIGNED_IN_PATHS: Record<Exclude<StudentPage, "skills">, string> = {
  results: "/students/me/results",
  courses: "/students/me/courses",
  curriculum: "/students/me/curriculum",
}

async function fetchSignedIn<T>(page: StudentPage): Promise<T> {
  if (page === "skills") return (await workforceApi.mySkills()) as T
  const { data } = await apiClient.GET(SIGNED_IN_PATHS[page] as never)
  return data as T
}

/** One of the student's pages, for whoever is looking: the signed-in student or the public lookup. */
export function useStudentData<T>(page: StudentPage) {
  const studentId = usePublicStudentId()
  return useQuery({
    queryKey: ["student", page, studentId ?? "me"],
    queryFn: () => (studentId ? fetchPublic<T>(page, studentId) : fetchSignedIn<T>(page)),
    retry: (count, error) => !(error instanceof StudentNotFoundError) && count < 2,
  })
}

/** The official PO attainment report as a PDF, or null when it could not be made. */
export function useStudentReport() {
  const studentId = usePublicStudentId()
  return {
    fileName: studentId ? `${studentId}_PO_Attainment_Report.pdf` : "PO_Attainment_Report.pdf",
    async fetch(): Promise<Blob | null> {
      if (studentId) {
        const res = await fetch(publicStudentUrl("results/pdf", studentId))
        return res.ok ? res.blob() : null
      }
      const { data, error } = await apiClient.GET("/students/me/results/pdf" as never, { parseAs: "blob" } as never)
      return error || !data ? null : (data as Blob)
    },
  }
}
