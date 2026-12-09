"use client"

import { useQueries, useQuery } from "@tanstack/react-query"
import { iqacApi, type FrameworkDetail } from "@/lib/api/iqac"

export const iqacKeys = {
  all: ["iqac"] as const,
  me: ["iqac", "me"] as const,
  departments: ["iqac", "departments"] as const,
  frameworks: (departmentId?: string) => ["iqac", "frameworks", departmentId ?? "all"] as const,
  framework: (id: string, departmentId?: string) => ["iqac", "framework", id, departmentId ?? "all"] as const,
  evidence: (filters: object) => ["iqac", "evidence", filters] as const,
  counts: (departmentId?: string) => ["iqac", "evidence-counts", departmentId ?? "all"] as const,
  detail: (id: string) => ["iqac", "evidence-detail", id] as const,
  plans: ["iqac", "plans"] as const,
  plan: (id: string, filters: object) => ["iqac", "plan", id, filters] as const,
  activity: (id: string) => ["iqac", "activity", id] as const,
  people: ["iqac", "people"] as const,
  criterionActivities: (id: string) => ["iqac", "criterion-activities", id] as const,
  cqi: (filters: object) => ["iqac", "cqi", filters] as const,
  cqiCounts: (departmentId?: string) => ["iqac", "cqi-counts", departmentId ?? "all"] as const,
  cqiItem: (id: string) => ["iqac", "cqi-item", id] as const,
  gapCandidates: ["iqac", "gap-candidates"] as const,
  meetings: ["iqac", "meetings"] as const,
  dashboard: ["iqac", "dashboard"] as const,
  surveys: ["iqac", "surveys"] as const,
  survey: (id: string) => ["iqac", "survey", id] as const,
  surveyResults: (id: string) => ["iqac", "survey-results", id] as const,
  surveyTemplates: ["iqac", "survey-templates"] as const,
  meeting: (id: string) => ["iqac", "meeting", id] as const,
}

export function useIqacMe() {
  return useQuery({ queryKey: iqacKeys.me, queryFn: iqacApi.me, staleTime: 5 * 60_000 })
}

export function useIqacDepartments() {
  return useQuery({ queryKey: iqacKeys.departments, queryFn: iqacApi.departments, staleTime: 5 * 60_000 })
}

/** Every framework with its standards and criteria: for choosing the criteria a document supports. */
export function useAllFrameworkDetails() {
  const { data: frameworks = [], isLoading } = useQuery({
    queryKey: iqacKeys.frameworks(),
    queryFn: () => iqacApi.frameworks(),
  })
  const details = useQueries({
    queries: frameworks.map((f) => ({
      queryKey: iqacKeys.framework(f.id),
      queryFn: () => iqacApi.framework(f.id),
    })),
  })
  return {
    isLoading: isLoading || details.some((d) => d.isLoading),
    frameworks: details.map((d) => d.data).filter((d): d is FrameworkDetail => !!d),
  }
}

export function criterionOptions(frameworks: FrameworkDetail[]) {
  const many = frameworks.length > 1
  return frameworks.flatMap((fw) =>
    fw.standard_list.flatMap((s) =>
      s.criteria.map((c) => ({
        value: c.id,
        label: `${many ? `${fw.code} ` : ""}${c.code} · ${c.title}`,
      })),
    ),
  )
}
