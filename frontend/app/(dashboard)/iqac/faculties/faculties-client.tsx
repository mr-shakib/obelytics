"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { AlertCircle, ArrowRight, Building2, FolderOpen, Settings2 } from "lucide-react"
import { PageHeader } from "@/components/shared/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { usePermission } from "@/hooks/use-permission"
import { ReadinessMeter } from "@/components/iqac/structure"
import { iqacStructureApi, structureKeys, UNASSIGNED_FACULTY, type FacultySummary } from "@/lib/api/iqac-structure"

function FacultyCard({ faculty }: { faculty: FacultySummary }) {
  return (
    <Link
      href={`/iqac/faculties/${faculty.id}`}
      className="group flex flex-col gap-4 rounded-xl border bg-card p-5 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
          {faculty.id === UNASSIGNED_FACULTY ? <FolderOpen className="h-5 w-5" /> : <Building2 className="h-5 w-5" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium leading-snug group-hover:underline">{faculty.name}</p>
          <p className="text-sm text-muted-foreground">
            {faculty.departments} department{faculty.departments === 1 ? "" : "s"} · {faculty.programs} program
            {faculty.programs === 1 ? "" : "s"}
          </p>
        </div>
        <ArrowRight className="mt-1 h-4 w-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
      </div>
      <div className="mt-auto space-y-3">
        <ReadinessMeter label="BAETE" readiness={faculty.baete}
          emptyText={faculty.engineering_programs ? "Not installed" : "No engineering programs"} />
        <ReadinessMeter label="BAC" readiness={faculty.bac} />
      </div>
    </Link>
  )
}

/** Every faculty of the institution, with how far its departments are through BAETE and BAC. */
export function FacultiesClient() {
  const { data, isLoading, error } = useQuery({ queryKey: structureKeys.faculties, queryFn: iqacStructureApi.faculties })
  const canManage = usePermission("department.create")
  const onlyUnassigned = !!data?.length && data.every((f) => f.id === UNASSIGNED_FACULTY)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Faculties"
        description="Choose a faculty to see its departments and where each stands against BAETE and BAC."
        actions={
          canManage ? (
            <Link href="/departments">
              <Button size="sm" variant="outline"><Settings2 /> Manage faculties</Button>
            </Link>
          ) : undefined
        }
      />
      {onlyUnassigned && (
        <p className="rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground">
          No faculties yet, so every department is listed under Unassigned.
          {canManage ? " Add faculties and choose each department's faculty under Departments." : ""}
        </p>
      )}
      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((i) => <div key={i} className="h-44 animate-pulse rounded-xl bg-muted" />)}
        </div>
      ) : error || !data ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the faculties</AlertTitle>
          <AlertDescription>{(error as Error | null)?.message}</AlertDescription>
        </Alert>
      ) : data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No departments yet.</p>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {data.map((f) => <FacultyCard key={f.id} faculty={f} />)}
          </div>
          <p className="text-xs text-muted-foreground">
            Readiness is the share of criteria with enough verified, current evidence, counted over the faculty&apos;s
            departments. BAETE accredits engineering programs only.
          </p>
        </>
      )}
    </div>
  )
}
