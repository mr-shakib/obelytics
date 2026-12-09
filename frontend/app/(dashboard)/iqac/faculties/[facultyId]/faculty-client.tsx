"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { AlertCircle, ArrowRight } from "lucide-react"
import { PageHeader } from "@/components/shared/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { IqacBreadcrumb, ReadinessMeter } from "@/components/iqac/structure"
import { iqacStructureApi, structureKeys, type DepartmentSummary } from "@/lib/api/iqac-structure"
import { cn } from "@/lib/utils"

function DepartmentCard({ facultyId, department: d }: { facultyId: string; department: DepartmentSummary }) {
  return (
    <Link
      href={`/iqac/faculties/${facultyId}/departments/${d.id}`}
      className="group flex flex-col gap-4 rounded-xl border bg-card p-5 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <div className="flex items-start gap-3">
        <span className="flex h-10 min-w-10 shrink-0 items-center justify-center rounded-lg bg-muted px-2 font-mono text-xs font-medium text-muted-foreground">
          {d.short_name}
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium leading-snug group-hover:underline">{d.name}</p>
          <div className="mt-1.5 flex flex-wrap gap-1">
            {d.programs.map((p) => (
              <Badge key={p.id} variant="outline" className="font-normal" title={p.title}>
                {p.acronym}
                {p.engineering && <span className="text-muted-foreground"> · BAETE</span>}
              </Badge>
            ))}
          </div>
        </div>
        <ArrowRight className="mt-1 h-4 w-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
      </div>
      <div className="mt-auto space-y-3">
        <ReadinessMeter label="BAETE" readiness={d.baete}
          emptyText={d.programs.some((p) => p.engineering) ? "Not installed" : "No engineering programs"} />
        <ReadinessMeter label="BAC" readiness={d.bac} />
      </div>
      <p className="flex gap-3 border-t pt-3 text-xs text-muted-foreground">
        <span>{d.pending_documents} document{d.pending_documents === 1 ? "" : "s"} in review</span>
        <span className={cn(d.open_cqi > 0 && "text-amber-700 dark:text-amber-400")}>
          {d.open_cqi} open CQI item{d.open_cqi === 1 ? "" : "s"}
        </span>
      </p>
    </Link>
  )
}

/** One faculty's departments, each with its BAETE and BAC readiness. */
export function FacultyClient({ facultyId }: { facultyId: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: structureKeys.faculty(facultyId),
    queryFn: () => iqacStructureApi.faculty(facultyId),
  })

  return (
    <div className="space-y-6">
      <div>
        <IqacBreadcrumb items={[{ label: "Faculties", href: "/iqac/faculties" }, { label: data?.short_name ?? "…" }]} />
        <PageHeader
          title={data?.name ?? "Faculty"}
          description={data?.description ?? "Choose a department to see its BAETE and BAC criteria."}
        />
      </div>
      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((i) => <div key={i} className="h-52 animate-pulse rounded-xl bg-muted" />)}
        </div>
      ) : error || !data ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the faculty</AlertTitle>
          <AlertDescription>{(error as Error | null)?.message}</AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
            <ReadinessMeter label="Faculty BAETE readiness" readiness={data.baete}
              emptyText={data.engineering_programs ? "Not installed" : "No engineering programs"} />
            <ReadinessMeter label="Faculty BAC readiness" readiness={data.bac} />
          </div>
          {data.department_list.length === 0 ? (
            <p className="text-sm text-muted-foreground">No departments in this faculty yet.</p>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {data.department_list.map((d) => <DepartmentCard key={d.id} facultyId={facultyId} department={d} />)}
            </div>
          )}
        </>
      )}
    </div>
  )
}
