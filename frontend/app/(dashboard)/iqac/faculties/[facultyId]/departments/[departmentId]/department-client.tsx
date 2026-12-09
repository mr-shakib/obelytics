"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, CheckCircle2, CircleDashed, Library, Loader2, XCircle } from "lucide-react"
import { toast } from "sonner"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ReadinessCard, StandardCard } from "@/components/iqac/framework-view"
import { readinessTone } from "@/components/iqac/structure"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import { iqacApi, type FrameworkDetail, type FrameworkSummary } from "@/lib/api/iqac"
import { iqacStructureApi, structureKeys, type ProgramOutcomes } from "@/lib/api/iqac-structure"
import { cn } from "@/lib/utils"

export type BodyTab = "baete" | "bac"

function OutcomeBars({ program }: { program: ProgramOutcomes }) {
  const attained = program.outcomes.filter((o) => o.attainment_pct != null && o.attainment_pct > o.target_pct).length
  const measured = program.outcomes.filter((o) => o.attainment_pct != null).length
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex flex-wrap items-baseline justify-between gap-2 text-base">
          <span>
            {program.acronym} <span className="font-normal text-muted-foreground">· program outcomes</span>
          </span>
          <span className="text-sm font-normal text-muted-foreground">
            {measured ? (
              <>
                <span className="font-medium text-foreground tabular-nums">{attained} of {program.outcomes.length}</span> attained
                {program.term && <> · {program.term}</>}
              </>
            ) : (
              "No published results yet"
            )}
          </span>
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Share of students who attained each PO. A PO is attained when that share is above the target (line).
        </p>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-x-8 gap-y-2.5 md:grid-cols-2">
          {program.outcomes.map((o) => {
            const pct = o.attainment_pct
            const ok = pct != null && pct > o.target_pct
            const Icon = pct == null ? CircleDashed : ok ? CheckCircle2 : XCircle
            return (
              <li key={o.code} className="grid grid-cols-[3rem_minmax(0,1fr)_3rem_1rem] items-center gap-2 text-sm"
                title={`${o.code} ${o.title}: ${pct == null ? "not measured" : `${pct}%`} (target above ${o.target_pct}%)`}>
                <span className="font-mono text-xs text-muted-foreground">{o.code}</span>
                <span className="min-w-0">
                  <span className="block truncate text-xs">{o.title}</span>
                  <span className="relative mt-1 block h-1.5 w-full rounded-full bg-muted">
                    {pct != null && (
                      <span
                        className={cn("block h-full rounded-full", ok ? "bg-emerald-500" : "bg-amber-400")}
                        style={{ width: `${Math.min(Math.max(pct, 2), 100)}%` }}
                      />
                    )}
                    <span className="absolute -top-0.5 h-2.5 w-px bg-foreground/60" style={{ left: `${o.target_pct}%` }} />
                  </span>
                </span>
                <span className="text-right tabular-nums text-muted-foreground">{pct == null ? "–" : `${pct}%`}</span>
                <Icon
                  className={cn("h-4 w-4", pct == null ? "text-muted-foreground" : ok ? "text-emerald-600" : "text-amber-600")}
                  aria-label={pct == null ? "Not measured" : ok ? "Attained" : "Not attained"}
                />
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}

function CriteriaList({ fw, noun }: { fw: FrameworkDetail; noun: string }) {
  const [onlyGaps, setOnlyGaps] = useState(false)
  const gaps = fw.criteria - fw.met
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">
          {noun === "Criterion" ? "Criteria" : "Standards"}
          <span className="ml-2 text-sm font-normal text-muted-foreground">
            {fw.standards} {noun === "Criterion" ? "criteria" : "standards"}, {fw.criteria} {noun === "Criterion" ? "sub-criteria" : "criteria"}
          </span>
        </h2>
        <Button size="sm" variant={onlyGaps ? "default" : "outline"} onClick={() => setOnlyGaps((v) => !v)} aria-pressed={onlyGaps}
          disabled={gaps === 0}>
          {onlyGaps ? `Showing the ${gaps} that need evidence` : "Show only what needs evidence"}
        </Button>
      </div>
      {fw.standard_list.map((s) => <StandardCard key={s.id} standard={s} onlyGaps={onlyGaps} noun={noun} />)}
      {fw.description && <p className="text-xs text-muted-foreground">{fw.description}</p>}
    </section>
  )
}

/** One accreditation body as a large tab: its name, what it covers and its readiness. */
function BodyTab({
  value,
  name,
  scope,
  readiness,
  emptyText,
}: {
  value: BodyTab
  name: string
  scope: string
  readiness: FrameworkSummary | null
  emptyText: string
}) {
  const pct = readiness?.readiness_pct
  return (
    <TabsTrigger
      value={value}
      className={cn(
        "group/body h-auto flex-col items-stretch justify-start gap-2 whitespace-normal rounded-xl border-border bg-muted/40 p-4 text-left text-muted-foreground",
        "hover:bg-muted/70 hover:text-foreground",
        "data-active:border-foreground data-active:bg-card data-active:text-foreground data-active:shadow-md data-active:ring-1 data-active:ring-foreground",
        "dark:data-active:border-foreground dark:data-active:bg-card",
      )}
    >
      <span className="flex items-start justify-between gap-3">
        <span>
          <span className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            {name}
            <span className="hidden rounded-full bg-foreground px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-background group-data-active/body:inline">
              Viewing
            </span>
          </span>
          <span className="block text-xs font-normal text-muted-foreground">{scope}</span>
        </span>
        <span className="text-right">
          <span className="block text-2xl font-semibold tabular-nums">{pct == null ? "–" : `${pct}%`}</span>
          <span className="block text-xs font-normal text-muted-foreground">
            {readiness ? `${readiness.met} of ${readiness.criteria} met` : emptyText}
          </span>
        </span>
      </span>
      <span className="block h-1.5 w-full overflow-hidden rounded-full bg-muted">
        {pct != null && (
          <span className={cn("block h-full rounded-full", readinessTone(pct))} style={{ width: `${Math.max(pct, pct ? 2 : 0)}%` }} />
        )}
      </span>
    </TabsTrigger>
  )
}

function NotInstalled({ body }: { body: "BAETE" | "BAC" }) {
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const install = useMutation({
    mutationFn: body === "BAETE" ? iqacApi.installBaete : iqacApi.installBac,
    onSuccess: () => {
      toast.success(`${body} criteria installed`)
      qc.invalidateQueries({ queryKey: iqacKeys.all })
    },
  })
  return (
    <Card>
      <CardContent className="flex flex-col items-start gap-2 pt-6">
        <p className="font-medium">The {body} criteria aren&apos;t installed yet</p>
        <p className="max-w-2xl text-sm text-muted-foreground">
          {body === "BAETE"
            ? "Install BAETE's nine criteria and their sub-criteria to track this department's engineering programs against them. The installed copy can be edited under Quality Standards to match the current manual."
            : "Install the BAC's ten standards and their criteria. The installed copy can be edited under Quality Standards to match the current manual."}
        </p>
        {me?.can_manage_framework ? (
          <Button size="sm" className="mt-1" onClick={() => install.mutate()} disabled={install.isPending}>
            {install.isPending ? <Loader2 className="animate-spin" /> : <Library />}
            Install the {body} criteria
          </Button>
        ) : (
          <p className="text-sm text-muted-foreground">Ask the IQAC Director to install them.</p>
        )}
      </CardContent>
    </Card>
  )
}

/**
 * A department's Quality Standards: a tab for BAETE (engineering programs) and one for BAC.
 * The header and the other sections come from the department layout.
 */
export function DepartmentClient({ departmentId, initialTab }: { departmentId: string; initialTab: BodyTab }) {
  const [tab, setTab] = useState<BodyTab>(initialTab)
  const { data, isLoading, error } = useQuery({
    queryKey: structureKeys.department(departmentId),
    queryFn: () => iqacStructureApi.department(departmentId),
  })

  const changeTab = (value: BodyTab) => {
    setTab(value)
    const url = new URL(window.location.href)
    url.searchParams.set("tab", value)
    window.history.replaceState(null, "", url)
  }

  const hasEngineering = (data?.programs.length ?? 0) > 0

  return (
    <div className="space-y-6">
      {isLoading ? (
        <div className="space-y-4">
          <div className="h-8 w-56 animate-pulse rounded-lg bg-muted" />
          <div className="h-32 animate-pulse rounded-xl bg-muted" />
          <div className="h-64 animate-pulse rounded-xl bg-muted" />
        </div>
      ) : error || !data ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the department</AlertTitle>
          <AlertDescription>{(error as Error | null)?.message}</AlertDescription>
        </Alert>
      ) : (
        <Tabs value={tab} onValueChange={(v) => changeTab(v as BodyTab)} className="gap-5">
          <TabsList className="grid h-auto w-full max-w-3xl group-data-horizontal/tabs:h-auto grid-cols-1 gap-3 rounded-none bg-transparent p-0 sm:grid-cols-2">
            <BodyTab
              value="baete"
              name="BAETE"
              scope="Engineering programs · 9 criteria"
              readiness={data.baete}
              emptyText={hasEngineering ? "Not installed" : "Not applicable"}
            />
            <BodyTab value="bac" name="BAC" scope="Every program · 10 standards" readiness={data.bac} emptyText="Not installed" />
          </TabsList>
          <div className="border-t" />

          <TabsContent value="baete" className="space-y-6">
            <p className="max-w-3xl text-sm text-muted-foreground">
              The Board of Accreditation for Engineering and Technical Education accredits engineering programs against nine
              criteria (manual ACC-MAN-02 v3.0) and BAETE&apos;s twelve program outcomes.
            </p>
            {!hasEngineering ? (
              <Card>
                <CardContent className="space-y-1 pt-6">
                  <p className="font-medium">No engineering programs in this department</p>
                  <p className="text-sm text-muted-foreground">
                    BAETE accredits engineering programs only. This department&apos;s programs are assessed under BAC.
                  </p>
                  <Button size="sm" variant="outline" className="mt-2" onClick={() => changeTab("bac")}>Open the BAC tab</Button>
                </CardContent>
              </Card>
            ) : !data.baete ? (
              <>
                <NotInstalled body="BAETE" />
                <section className="space-y-4">
                  <h2 className="text-lg font-semibold">Program outcomes</h2>
                  {data.programs.map((p) => <OutcomeBars key={p.id} program={p} />)}
                </section>
              </>
            ) : (
              <>
                <ReadinessCard fw={data.baete} label="BAETE readiness" />
                <section className="space-y-4">
                  <h2 className="text-lg font-semibold">Program outcomes</h2>
                  {data.programs.map((p) => <OutcomeBars key={p.id} program={p} />)}
                </section>
                <CriteriaList fw={data.baete} noun="Criterion" />
              </>
            )}
          </TabsContent>

          <TabsContent value="bac" className="space-y-6">
            <p className="max-w-3xl text-sm text-muted-foreground">
              The Bangladesh Accreditation Council assesses every program against ten standards. Coverage here counts this
              department&apos;s documents and institution-wide ones.
            </p>
            {!data.bac ? (
              <NotInstalled body="BAC" />
            ) : (
              <>
                <ReadinessCard fw={data.bac} label="BAC readiness" />
                <CriteriaList fw={data.bac} noun="Standard" />
              </>
            )}
          </TabsContent>
        </Tabs>
      )}
    </div>
  )
}
