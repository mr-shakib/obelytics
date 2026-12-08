"use client"

import Link from "next/link"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlertCircle, AlertTriangle, ArrowRight, CalendarClock, CheckCircle2, FileDown, FileUp, Info, Loader2,
} from "lucide-react"
import { toast } from "sonner"
import { PageHeader } from "@/components/shared/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { formatDate } from "@/components/iqac/badges"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import { iqacApi, type AttentionItem, type IqacDashboard } from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const SEVERITY: Record<AttentionItem["severity"], { icon: typeof AlertCircle; className: string; label: string }> = {
  high: { icon: AlertCircle, className: "text-red-600 dark:text-red-400", label: "Urgent" },
  medium: { icon: AlertTriangle, className: "text-amber-600 dark:text-amber-400", label: "Soon" },
  low: { icon: Info, className: "text-sky-600 dark:text-sky-400", label: "Note" },
}

function ScoreCard({ data }: { data: IqacDashboard }) {
  const { value, components } = data.score
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">Quality score</CardTitle>
        <p className="text-xs text-muted-foreground">
          An internal indicator from the IQAC&apos;s own records, not a BAC rating. Parts with nothing to measure yet are left out.
        </p>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex items-baseline gap-2">
          <span className="text-5xl font-semibold tabular-nums">{value == null ? "–" : Math.round(value)}</span>
          <span className="text-sm text-muted-foreground">of 100</span>
        </div>
        <ul className="space-y-3">
          {components.map((c) => (
            <li key={c.key} className="space-y-1" title={c.detail}>
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span>
                  {c.label} <span className="text-xs text-muted-foreground">· weight {c.weight}%</span>
                </span>
                <span className="font-medium tabular-nums">{c.value == null ? "n/a" : Math.round(c.value)}</span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-muted">
                {c.value != null && (
                  <div className="h-full rounded-full bg-sky-600 dark:bg-sky-400" style={{ width: `${Math.max(c.value, 1)}%` }} />
                )}
              </div>
              <p className="text-xs text-muted-foreground">{c.detail}</p>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

function AttentionCard({ items }: { items: AttentionItem[] }) {
  return (
    <Card>
      <CardHeader className="pb-2"><CardTitle className="text-base">Needs attention</CardTitle></CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <CheckCircle2 className="h-4 w-4 text-emerald-600" /> Nothing outstanding.
          </p>
        ) : (
          <ul className="divide-y">
            {items.map((a, i) => {
              const meta = SEVERITY[a.severity]
              const Icon = meta.icon
              return (
                <li key={i}>
                  <Link href={a.href} className="group flex gap-3 py-2.5 text-sm">
                    <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", meta.className)} aria-label={meta.label} />
                    <span className="min-w-0 flex-1">
                      <span className="font-medium group-hover:underline">{a.title}</span>
                      {a.detail && <span className="block text-xs text-muted-foreground">{a.detail}</span>}
                    </span>
                    <ArrowRight className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
                  </Link>
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function StandardsCard({ data }: { data: IqacDashboard }) {
  if (!data.framework) return null
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">{data.framework.code} readiness by standard</CardTitle>
        <p className="text-xs text-muted-foreground">
          Criteria met with verified, current evidence: {data.framework.met} of {data.framework.criteria} ({data.framework.readiness_pct}%)
        </p>
      </CardHeader>
      <CardContent>
        <ul className="space-y-2">
          {data.standards.map((s) => {
            const pct = s.total ? (100 * s.met) / s.total : 0
            return (
              <li key={s.code}>
                <Link href="/iqac/standards" className="group grid grid-cols-[2rem_minmax(0,1fr)_3.5rem] items-center gap-3 text-sm"
                  title={`Standard ${s.code}: ${s.met} of ${s.total} criteria met`}>
                  <span className="font-mono text-xs text-muted-foreground">{s.code}</span>
                  <span className="min-w-0">
                    <span className="block truncate group-hover:underline">{s.title}</span>
                    <span className="mt-1 block h-1.5 w-full rounded-full bg-muted">
                      <span className="block h-full rounded-full bg-sky-600 dark:bg-sky-400" style={{ width: `${Math.max(pct, pct ? 2 : 0)}%` }} />
                    </span>
                  </span>
                  <span className="text-right tabular-nums text-muted-foreground">{s.met}/{s.total}</span>
                </Link>
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}

function Tile({ title, href, figure, caption, children }: {
  title: string; href: string; figure: string; caption: string; children?: React.ReactNode
}) {
  return (
    <Link href={href} className="group rounded-xl border bg-card p-4 transition-colors hover:bg-muted/40">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{title}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{figure}</p>
      <p className="text-sm text-muted-foreground">{caption}</p>
      {children && <div className="mt-2 space-y-0.5 text-xs text-muted-foreground">{children}</div>}
    </Link>
  )
}

function AnnualReport({ year, canFile }: { year: string; canFile: boolean }) {
  const qc = useQueryClient()
  const [downloading, setDownloading] = useState(false)
  const file = useMutation({
    mutationFn: () => iqacApi.fileAnnualReport(year, []),
    onSuccess: () => { toast.success("Annual report filed in the evidence vault for review"); qc.invalidateQueries({ queryKey: iqacKeys.all }) },
  })
  return (
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="outline" disabled={downloading} onClick={async () => {
        setDownloading(true)
        try { await iqacApi.downloadAnnualReport(year) } finally { setDownloading(false) }
      }}>
        {downloading ? <Loader2 className="animate-spin" /> : <FileDown />} Annual report {year}
      </Button>
      {canFile && (
        <Button size="sm" variant="outline" disabled={file.isPending} onClick={() => file.mutate()}
          title="Generate the report and file it in the evidence vault">
          {file.isPending ? <Loader2 className="animate-spin" /> : <FileUp />} File in vault
        </Button>
      )}
    </div>
  )
}

/** The IQAC's view of the institution's quality: score, readiness, and what needs doing. */
export function IqacDashboardClient() {
  const { data: me } = useIqacMe()
  const { data, isLoading, error } = useQuery({ queryKey: iqacKeys.dashboard, queryFn: iqacApi.dashboard })
  const isIqac = !!me && (me.can_manage_plan || me.can_manage_cqi || me.can_review)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Quality Dashboard"
        description="Where the institution stands against its quality standards, and what the IQAC should do next."
        actions={data && isIqac ? <AnnualReport year={data.academic_year} canFile={!!me?.can_upload} /> : undefined}
      />
      {isLoading ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="h-80 animate-pulse rounded-xl bg-muted" />
          <div className="h-80 animate-pulse rounded-xl bg-muted" />
        </div>
      ) : error || !data ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the dashboard</AlertTitle>
          <AlertDescription>{(error as Error | null)?.message}</AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <ScoreCard data={data} />
            <AttentionCard items={data.attention} />
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Tile title="Evidence" href="/iqac/evidence" figure={String(data.evidence.verified)}
              caption={`verified of ${data.evidence.total} documents`}>
              <p>{data.evidence.pending_review} waiting for review</p>
              <p>{data.evidence.expired} expired, {data.evidence.expiring} expiring soon</p>
            </Tile>
            <Tile title="Work plan" href="/iqac/plan"
              figure={data.plan ? `${data.plan.counts.progress_pct}%` : "–"}
              caption={data.plan ? `${data.plan.academic_year} plan completed` : "No plan yet"}>
              {data.plan && (
                <>
                  <p>{data.plan.counts.done} done, {data.plan.counts.in_progress} in progress</p>
                  <p className={cn(data.plan.counts.overdue > 0 && "text-red-700 dark:text-red-400")}>{data.plan.counts.overdue} overdue</p>
                </>
              )}
            </Tile>
            <Tile title="CQI register" href="/iqac/cqi"
              figure={String(data.cqi.identified + data.cqi.planned + data.cqi.implemented)} caption="open improvement items">
              <p>{data.cqi.implemented} waiting for an effectiveness review</p>
              <p>{data.cqi.closed} closed as effective, <span className={cn(data.cqi.overdue > 0 && "text-red-700 dark:text-red-400")}>{data.cqi.overdue} overdue</span></p>
            </Tile>
            <Tile title="Meetings" href="/iqac/meetings" figure={String(data.meetings_this_year)}
              caption={`held in ${data.academic_year}`}>
              <p>Last: {data.last_meeting ? formatDate(data.last_meeting.held_on) : "none recorded"}</p>
              <p className="flex items-center gap-1">
                <CalendarClock className="h-3 w-3" /> Next: {data.next_meeting ? formatDate(data.next_meeting.held_on) : "not scheduled"}
              </p>
            </Tile>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <StandardsCard data={data} />
            {data.departments.length > 0 && (
              <Card>
                <CardHeader className="pb-2"><CardTitle className="text-base">Departments</CardTitle></CardHeader>
                <CardContent className="px-0">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="pl-6">Department</TableHead>
                        <TableHead className="text-right">Verified docs</TableHead>
                        <TableHead className="text-right">In review</TableHead>
                        <TableHead className="text-right">Overdue activities</TableHead>
                        <TableHead className="pr-6 text-right">Open CQI</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.departments.map((d) => (
                        <TableRow key={d.id}>
                          <TableCell className="max-w-56 truncate pl-6" title={d.name}>{d.name}</TableCell>
                          <TableCell className="text-right tabular-nums">{d.verified_documents}</TableCell>
                          <TableCell className="text-right tabular-nums">{d.pending_documents}</TableCell>
                          <TableCell className={cn("text-right tabular-nums", d.overdue_activities > 0 && "font-medium text-red-700 dark:text-red-400")}>
                            {d.overdue_activities}
                          </TableCell>
                          <TableCell className="pr-6 text-right tabular-nums">
                            {d.open_cqi}
                            {d.overdue_cqi > 0 && <span className="text-red-700 dark:text-red-400"> ({d.overdue_cqi} late)</span>}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            )}
          </div>
        </>
      )}
    </div>
  )
}
