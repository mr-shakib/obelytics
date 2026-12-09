"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { Award, CalendarCheck, ClipboardList, RefreshCcwDot, Vault, type LucideIcon } from "lucide-react"
import { PageHeader } from "@/components/shared/page-header"
import { IqacBreadcrumb } from "@/components/iqac/structure"
import { iqacKeys } from "@/components/iqac/use-iqac"
import { iqacApi } from "@/lib/api/iqac"
import { iqacStructureApi, structureKeys } from "@/lib/api/iqac-structure"
import { cn } from "@/lib/utils"

type Section = { path: string; label: string; icon: LucideIcon; detail: string | null }

/** The department's own counts for the section cards; each query is shared with its section. */
function useSectionCounts(departmentId: string) {
  const evidence = useQuery({ queryKey: iqacKeys.counts(departmentId), queryFn: () => iqacApi.counts(departmentId) })
  const cqi = useQuery({ queryKey: iqacKeys.cqiCounts(departmentId), queryFn: () => iqacApi.cqiCounts(departmentId) })
  const plans = useQuery({ queryKey: iqacKeys.plans, queryFn: iqacApi.plans })
  // The plan the Work Plan section opens: the approved one, else the latest.
  const plan = plans.data?.find((p) => p.status === "APPROVED") ?? plans.data?.[0]
  const planFilters = { department_id: departmentId }
  const activities = useQuery({
    queryKey: iqacKeys.plan(plan?.id ?? "", planFilters),
    queryFn: () => iqacApi.plan(plan!.id, planFilters),
    enabled: !!plan,
  })
  const surveys = useQuery({ queryKey: iqacKeys.surveys, queryFn: iqacApi.surveys })

  const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
  const c = cqi.data
  return {
    evidence: evidence.data ? plural(evidence.data.total, "document") : null,
    plan: plans.data && !plan ? "No plan yet" : activities.data ? plural(activities.data.activities.length, "activity", "activities") : null,
    cqi: c ? `${c.total - c.closed - c.dropped} open` : null,
    surveys: surveys.data ? plural(surveys.data.filter((s) => s.department_id === departmentId).length, "survey") : null,
  }
}

/**
 * A department's IQAC page: its header and, like the sidebar, its Quality Standards, Evidence
 * Vault, Work Plan, CQI Register and Surveys, each showing only this department.
 */
export function DepartmentShell({
  facultyId,
  departmentId,
  children,
}: {
  facultyId: string
  departmentId: string
  children: React.ReactNode
}) {
  const pathname = usePathname()
  const base = `/iqac/faculties/${facultyId}/departments/${departmentId}`
  const { data } = useQuery({
    queryKey: structureKeys.department(departmentId),
    queryFn: () => iqacStructureApi.department(departmentId),
  })
  const counts = useSectionCounts(departmentId)

  const sections: Section[] = [
    { path: "", label: "Quality Standards", icon: Award, detail: "BAETE and BAC" },
    { path: "/evidence", label: "Evidence Vault", icon: Vault, detail: counts.evidence },
    { path: "/plan", label: "Work Plan", icon: CalendarCheck, detail: counts.plan },
    { path: "/cqi", label: "CQI Register", icon: RefreshCcwDot, detail: counts.cqi },
    { path: "/surveys", label: "Surveys", icon: ClipboardList, detail: counts.surveys },
  ]
  const current = sections.find((s) => s.path && pathname.startsWith(base + s.path)) ?? sections[0]
  const faculty = data?.faculty
  const department = data?.department

  return (
    <div className="space-y-6">
      <div>
        <IqacBreadcrumb
          items={[
            { label: "Faculties", href: "/iqac/faculties" },
            { label: faculty?.short_name ?? "Faculty", href: `/iqac/faculties/${faculty?.id ?? facultyId}` },
            current.path
              ? { label: department?.short_name ?? "…", href: base }
              : { label: department?.short_name ?? "…" },
            ...(current.path ? [{ label: current.label }] : []),
          ]}
        />
        <PageHeader
          title={department?.name ?? "Department"}
          description={faculty ? `${faculty.name} · this department's quality work` : undefined}
        />
      </div>

      <nav aria-label="Department sections" className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
        {sections.map((s) => {
          const active = s === current
          const Icon = s.icon
          return (
            <Link
              key={s.label}
              href={base + s.path}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-2.5 rounded-xl border p-3 text-sm transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                active
                  ? "border-foreground bg-card text-foreground shadow-sm ring-1 ring-foreground"
                  : "bg-muted/40 text-muted-foreground hover:bg-muted/70 hover:text-foreground",
              )}
            >
              <span className={cn(
                "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg",
                active ? "bg-foreground text-background" : "bg-background",
              )}>
                <Icon className="h-4 w-4" />
              </span>
              <span className="min-w-0">
                <span className="block font-medium leading-tight text-foreground">{s.label}</span>
                <span className="block truncate text-xs text-muted-foreground">{s.detail ?? "…"}</span>
              </span>
            </Link>
          )
        })}
      </nav>

      <div className="border-t pt-6">{children}</div>
    </div>
  )
}
