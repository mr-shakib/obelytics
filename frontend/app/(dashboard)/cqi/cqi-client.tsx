"use client"

import { Fragment, useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ChevronDown, ChevronRight, Info, Search, X } from "lucide-react"
import { toast } from "sonner"

import { PageHeader } from "@/components/shared/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { type COGap, cqiApi, type GapKind, type GapStatus, type POGap } from "@/lib/api/cqi"
import { type Dictionary, useI18n } from "@/lib/i18n"
import { usePermission } from "@/hooks/use-permission"
import { useAppStore } from "@/lib/stores/app-store"
import { cn } from "@/lib/utils"

type Filter = "action" | "all" | "WAIVED" | "CLOSED"
const FILTERS: Filter[] = ["action", "all", "WAIVED", "CLOSED"]
const ALL_PROGRAMS = "__all__"
const MIN_REASON = 10

const STATUS_CLASS: Record<GapStatus, string> = {
  OPEN: "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300",
  ADDRESSED: "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300",
  CLOSED: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300",
  WAIVED: "border-border bg-muted text-muted-foreground",
}

function matches(status: GapStatus, filter: Filter) {
  if (filter === "all") return true
  if (filter === "action") return status === "OPEN" || status === "ADDRESSED"
  return status === filter
}

/** "33.33" → "33.3"; "50.00" → "50". */
function pct(value: string) {
  return Number(value).toLocaleString("en", { maximumFractionDigits: 1 })
}

type WaiveTarget = { kind: GapKind; id: string; label: string }
type FocusSection = { id: string; label: string }

export function CqiClient() {
  const { t } = useI18n()
  const tc = t.cqi
  const qc = useQueryClient()
  const activeProgramId = useAppStore((s) => s.activeProgramId)
  const [chosenProgram, setChosenProgram] = useState<string | null>(null)
  const [chosenTerm, setChosenTerm] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>("action")
  const [chosenTab, setChosenTab] = useState<GapKind | null>(null)
  const [search, setSearch] = useState("")
  const [focus, setFocus] = useState<FocusSection | null>(null)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [waiving, setWaiving] = useState<WaiveTarget | null>(null)

  const { data: filters, isLoading: filtersLoading } = useQuery({
    queryKey: ["cqi", "filters"],
    queryFn: cqiApi.filters,
  })
  const programs = filters?.programs ?? []
  const terms = filters?.terms ?? []
  const canWaive = filters?.can_waive ?? false
  // The paper check and improvement plans are the module leader's; teachers see gaps only.
  const canPlan = usePermission("integrity.read")

  // One program in scope: that one. Otherwise the header's program, if it has gaps; else all.
  const defaultProgram =
    programs.length === 1
      ? programs[0].id
      : programs.some((p) => p.id === activeProgramId) ? activeProgramId : ALL_PROGRAMS
  const programChoice = chosenProgram ?? defaultProgram ?? ALL_PROGRAMS
  const programId = programChoice === ALL_PROGRAMS ? null : programChoice
  const termId = chosenTerm ?? terms[0]?.id ?? null

  const { data: poGaps = [], isLoading: poLoading } = useQuery({
    queryKey: ["cqi", "po", programId, termId],
    queryFn: () => cqiApi.poGaps(programId, termId),
    enabled: termId !== null,
  })
  const { data: coGaps = [], isLoading: coLoading } = useQuery({
    queryKey: ["cqi", "co", programId, termId],
    queryFn: () => cqiApi.coGaps(programId, termId),
    enabled: termId !== null,
  })

  const reopen = useMutation({
    mutationFn: ({ kind, id }: { kind: GapKind; id: string }) => cqiApi.reopen(kind, id),
    onSuccess: () => {
      toast.success(tc.reopened)
      qc.invalidateQueries({ queryKey: ["cqi"] })
    },
  })

  const shownPo = poGaps.filter((g) => matches(g.status, filter))
  // Open on program outcomes, unless only course outcomes need action this term.
  const tab: GapKind =
    chosenTab ?? (poGaps.some((g) => matches(g.status, "action")) || !coGaps.length ? "po" : "co")
  const needle = search.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const shownCo = coGaps.filter((g) => {
    if (!matches(g.status, filter)) return false
    if (focus && g.section_offering_id !== focus.id) return false
    if (needle.length === 0) return true
    const haystack = [
      g.course_code, g.course_title, g.section_name, g.batch_name, g.co_code, ...g.teachers,
    ].join(" ").toLowerCase()
    return needle.every((word) => haystack.includes(word))
  })

  const tiles = [
    { label: tc.tiles.poAction, value: poGaps.filter((g) => matches(g.status, "action")).length, tone: "text-red-600 dark:text-red-400" },
    { label: tc.tiles.coOpen, value: coGaps.filter((g) => g.status === "OPEN").length, tone: "text-red-600 dark:text-red-400" },
    { label: tc.tiles.coAddressed, value: coGaps.filter((g) => g.status === "ADDRESSED").length, tone: "text-amber-600 dark:text-amber-400" },
    {
      label: tc.tiles.resolved,
      value: [...poGaps, ...coGaps].filter((g) => g.status === "CLOSED" || g.status === "WAIVED").length,
      tone: "text-muted-foreground",
    },
  ]

  function showSection(section: FocusSection) {
    setFocus(section)
    setSearch("")
    setChosenTab("co")
  }

  const loading = poLoading || coLoading

  return (
    <div className="max-w-7xl space-y-6">
      <PageHeader title={tc.title} description={tc.description} />

      {filtersLoading ? (
        <div className="h-24 animate-pulse rounded-lg bg-muted" />
      ) : terms.length === 0 ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">{tc.noGapsYet}</CardContent>
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3">
            {programs.length > 1 && (
              <div className="space-y-1.5">
                <Label>{tc.program}</Label>
                <Select value={programChoice} onValueChange={(v) => v && setChosenProgram(v as string)}>
                  <SelectTrigger className="w-56">
                    <SelectValue>
                      {programChoice === ALL_PROGRAMS
                        ? tc.allPrograms
                        : programs.find((p) => p.id === programChoice)?.acronym}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ALL_PROGRAMS}>{tc.allPrograms}</SelectItem>
                    {programs.map((p) => (
                      <SelectItem key={p.id} value={p.id}>{p.acronym} · {p.title}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
            <div className="space-y-1.5">
              <Label>{tc.term}</Label>
              <Select value={termId} onValueChange={(v) => { if (v) { setChosenTerm(v as string); setChosenTab(null); setFocus(null); setExpanded(null) } }}>
                <SelectTrigger className="w-56">
                  <SelectValue placeholder={tc.chooseTerm}>
                    {terms.find((term) => term.id === termId)?.name}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {terms.map((term) => (
                    <SelectItem key={term.id} value={term.id}>{term.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>{tc.show}</Label>
              <div className="inline-flex rounded-lg border p-0.5">
                {FILTERS.map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => setFilter(f)}
                    className={cn(
                      "rounded-md px-3 py-1 text-sm transition-colors",
                      filter === f ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {tc.filter[f]}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {tiles.map((tile) => (
              <Card key={tile.label} size="sm">
                <CardContent>
                  <p className={cn("text-2xl font-semibold tabular-nums", tile.value > 0 && tile.tone)}>
                    {loading ? "–" : tile.value}
                  </p>
                  <p className="text-xs text-muted-foreground">{tile.label}</p>
                </CardContent>
              </Card>
            ))}
          </div>

          <p className="flex gap-2 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>{tc.how}</span>
          </p>

          <Tabs value={tab} onValueChange={(v) => setChosenTab(v as GapKind)}>
            <TabsList>
              <TabsTrigger value="po">{tc.tabs.po(shownPo.length)}</TabsTrigger>
              <TabsTrigger value="co">{tc.tabs.co(shownCo.length)}</TabsTrigger>
            </TabsList>

            <TabsContent value="po" className="mt-3">
              <Card>
                <CardContent>
                  {loading ? (
                    <p className="py-6 text-sm text-muted-foreground">{tc.loading}</p>
                  ) : shownPo.length === 0 ? (
                    <p className="py-6 text-sm text-muted-foreground">{tc.noneMatch}</p>
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead className="w-8" />
                          <TableHead>{tc.columns.po}</TableHead>
                          <TableHead>{tc.columns.attainment}</TableHead>
                          <TableHead>{tc.columns.sectionsMet}</TableHead>
                          <TableHead>{tc.columns.status}</TableHead>
                          <TableHead className="w-28" />
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {shownPo.map((gap) => {
                          const open = expanded === gap.id
                          return (
                            <Fragment key={gap.id}>
                              <TableRow className="cursor-pointer" onClick={() => setExpanded(open ? null : gap.id)}>
                                <TableCell>
                                  {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                                </TableCell>
                                <TableCell className="max-w-md whitespace-normal">
                                  <p className="font-medium">
                                    {gap.po_code}
                                    {programId === null && gap.program_acronym && (
                                      <span className="ml-2 text-xs font-normal text-muted-foreground">{gap.program_acronym}</span>
                                    )}
                                  </p>
                                  <p className="line-clamp-2 text-xs text-muted-foreground">{gap.po_statement}</p>
                                </TableCell>
                                <TableCell className="tabular-nums">
                                  <span className="font-medium">{pct(gap.aggregate_attainment_pct)}%</span>
                                  <span className="ml-1.5 text-xs text-muted-foreground">{tc.bar(pct(gap.threshold_pct))}</span>
                                </TableCell>
                                <TableCell className="tabular-nums">
                                  {tc.sectionsMet(gap.attained_offering_count, gap.contributing_offering_count)}
                                </TableCell>
                                <TableCell className="whitespace-normal">
                                  <StatusCell gap={gap} t={t} />
                                </TableCell>
                                <TableCell onClick={(e) => e.stopPropagation()}>
                                  <GapActions
                                    status={gap.status}
                                    canWaive={canWaive}
                                    t={t}
                                    busy={reopen.isPending}
                                    onWaive={() => setWaiving({ kind: "po", id: gap.id, label: `${gap.po_code} (${gap.term_name})` })}
                                    onReopen={() => reopen.mutate({ kind: "po", id: gap.id })}
                                  />
                                </TableCell>
                              </TableRow>
                              {open && (
                                <TableRow className="hover:bg-transparent">
                                  <TableCell />
                                  <TableCell colSpan={5} className="whitespace-normal">
                                    <PoGapSections gapId={gap.id} t={t} onShow={showSection} />
                                  </TableCell>
                                </TableRow>
                              )}
                            </Fragment>
                          )
                        })}
                      </TableBody>
                    </Table>
                  )}
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="co" className="mt-3 space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative w-full sm:w-80">
                  <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder={tc.search}
                    className="pl-8"
                  />
                </div>
                {focus && (
                  <Badge variant="secondary" className="h-7 gap-1 pr-1">
                    {focus.label}
                    <button type="button" onClick={() => setFocus(null)} aria-label="Clear" className="rounded p-0.5 hover:bg-muted">
                      <X className="size-3.5" />
                    </button>
                  </Badge>
                )}
              </div>
              <Card>
                <CardContent>
                  {loading ? (
                    <p className="py-6 text-sm text-muted-foreground">{tc.loading}</p>
                  ) : shownCo.length === 0 ? (
                    <p className="py-6 text-sm text-muted-foreground">{tc.noneMatch}</p>
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{tc.columns.course}</TableHead>
                          <TableHead>{tc.columns.co}</TableHead>
                          <TableHead>{tc.columns.students}</TableHead>
                          <TableHead>{tc.columns.teacher}</TableHead>
                          <TableHead>{tc.columns.plan}</TableHead>
                          <TableHead>{tc.columns.status}</TableHead>
                          <TableHead className="w-28" />
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {shownCo.map((gap) => (
                          <CoGapRow
                            key={gap.id}
                            gap={gap}
                            t={t}
                            canWaive={canWaive}
                            canPlan={canPlan}
                            busy={reopen.isPending}
                            onWaive={() => setWaiving({
                              kind: "co",
                              id: gap.id,
                              label: `${gap.co_code} · ${gap.course_code} ${gap.section_name}`,
                            })}
                            onReopen={() => reopen.mutate({ kind: "co", id: gap.id })}
                          />
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </>
      )}

      <WaiveDialog target={waiving} onClose={() => setWaiving(null)} t={t} />
    </div>
  )
}

function StatusCell({ gap, t }: { gap: COGap | POGap; t: Dictionary }) {
  const tc = t.cqi
  return (
    <div className="space-y-1">
      <Badge variant="outline" className={STATUS_CLASS[gap.status]}>{tc.status[gap.status]}</Badge>
      {gap.status === "WAIVED" && gap.waiver_reason && (
        <p className="max-w-56 text-xs text-muted-foreground">
          <span className="font-medium">{tc.waivedBy(gap.waived_by_name)}:</span> {gap.waiver_reason}
        </p>
      )}
    </div>
  )
}

function GapActions({
  status, canWaive, t, busy, onWaive, onReopen,
}: {
  status: GapStatus
  canWaive: boolean
  t: Dictionary
  busy: boolean
  onWaive: () => void
  onReopen: () => void
}) {
  if (!canWaive) return null
  if (status === "OPEN" || status === "ADDRESSED") {
    return <Button size="sm" variant="outline" onClick={onWaive}>{t.cqi.waive}</Button>
  }
  if (status === "WAIVED") {
    return <Button size="sm" variant="ghost" disabled={busy} onClick={onReopen}>{t.cqi.reopen}</Button>
  }
  return null
}

function CoGapRow({
  gap, t, canWaive, canPlan, busy, onWaive, onReopen,
}: {
  gap: COGap
  t: Dictionary
  canWaive: boolean
  canPlan: boolean
  busy: boolean
  onWaive: () => void
  onReopen: () => void
}) {
  const tc = t.cqi
  const planHref = `/integrity?section=${gap.section_offering_id}`
  return (
    <TableRow>
      <TableCell className="max-w-60 whitespace-normal">
        <p className="font-medium">{gap.course_code} <span className="font-normal">{gap.course_title}</span></p>
        <p className="text-xs text-muted-foreground">
          {tc.section(gap.section_name ?? "", gap.batch_name ?? "")}
        </p>
      </TableCell>
      <TableCell className="max-w-72 whitespace-normal">
        <p className="font-medium">{gap.co_code}</p>
        <p className="line-clamp-2 text-xs text-muted-foreground">{gap.co_statement}</p>
      </TableCell>
      <TableCell className="whitespace-normal tabular-nums">
        <p className="font-medium">
          {tc.studentsReached(gap.students_above_threshold, gap.total_students, pct(gap.threshold_pct))}
        </p>
        <p className="text-xs text-muted-foreground">
          {tc.share(pct(gap.attainment_pct), pct(gap.threshold_pct))} · {tc.average(pct(gap.average_score_pct))}
        </p>
      </TableCell>
      <TableCell className="max-w-44 whitespace-normal text-sm">
        {gap.teachers.length ? gap.teachers.join(", ") : <span className="text-muted-foreground">{tc.noTeacher}</span>}
      </TableCell>
      <TableCell className="whitespace-normal text-sm">
        {gap.plan ? (
          <div className="space-y-0.5">
            <p className="text-xs text-muted-foreground">
              {gap.plan.co_interventions > 0
                ? tc.plan.accepted(gap.plan.co_accepted, gap.plan.co_interventions)
                : tc.plan.noneForCo}
            </p>
            {canPlan && <Link href={planHref} className="text-sm font-medium text-primary underline underline-offset-4">{tc.plan.open}</Link>}
          </div>
        ) : (
          <div className="space-y-0.5">
            <p className="text-xs text-muted-foreground">{tc.plan.none}</p>
            {canPlan && <Link href={planHref} className="text-sm font-medium text-primary underline underline-offset-4">{tc.plan.make}</Link>}
          </div>
        )}
      </TableCell>
      <TableCell className="whitespace-normal">
        <StatusCell gap={gap} t={t} />
      </TableCell>
      <TableCell>
        <GapActions status={gap.status} canWaive={canWaive} t={t} busy={busy} onWaive={onWaive} onReopen={onReopen} />
      </TableCell>
    </TableRow>
  )
}

function PoGapSections({
  gapId, t, onShow,
}: {
  gapId: string
  t: Dictionary
  onShow: (section: FocusSection) => void
}) {
  const tc = t.cqi
  const { data: sections, isLoading } = useQuery({
    queryKey: ["cqi", "po-sections", gapId],
    queryFn: () => cqiApi.poGapSections(gapId),
  })
  if (isLoading) return <p className="py-2 text-xs text-muted-foreground">{tc.sections.loading}</p>
  if (!sections?.length) return <p className="py-2 text-xs text-muted-foreground">{tc.sections.none}</p>
  return (
    <div className="space-y-2 py-1">
      <p className="text-xs font-medium text-muted-foreground">{tc.sections.title}</p>
      <div className="divide-y rounded-md border">
        {sections.map((s) => (
          <div key={s.section_offering_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2 text-sm">
            <div className="min-w-56 flex-1">
              <p>
                <span className="font-medium">{s.course_code}</span> {s.course_title}
              </p>
              <p className="text-xs text-muted-foreground">{tc.section(s.section_name, s.batch_name)}</p>
            </div>
            <span className={cn("w-16 text-right font-medium tabular-nums", !s.is_attained && "text-red-600 dark:text-red-400")}>
              {pct(s.attainment_pct)}%
            </span>
            <Badge
              variant="outline"
              className={s.is_attained ? STATUS_CLASS.CLOSED : STATUS_CLASS.OPEN}
            >
              {s.is_attained ? t.common.attained : t.common.notAttained}
            </Badge>
            <span className="w-36 text-xs text-muted-foreground">{tc.sections.openCoGaps(s.open_co_gaps)}</span>
            {s.open_co_gaps > 0 ? (
              <Button
                size="sm"
                variant="link"
                className="h-auto px-0"
                onClick={() => onShow({ id: s.section_offering_id, label: `${s.course_code} · ${s.section_name}` })}
              >
                {tc.sections.showGaps}
              </Button>
            ) : (
              <span className="w-28" />
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

function WaiveDialog({ target, onClose, t }: { target: WaiveTarget | null; onClose: () => void; t: Dictionary }) {
  const tc = t.cqi
  const qc = useQueryClient()
  const [reason, setReason] = useState("")
  const waive = useMutation({
    mutationFn: () => cqiApi.waive(target!.kind, target!.id, reason.trim()),
    onSuccess: () => {
      toast.success(tc.waived)
      qc.invalidateQueries({ queryKey: ["cqi"] })
      setReason("")
      onClose()
    },
  })
  const tooShort = reason.trim().length < MIN_REASON

  return (
    <Dialog open={target !== null} onOpenChange={(open) => { if (!open) { setReason(""); onClose() } }}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{target ? tc.waiveTitle(target.label) : ""}</DialogTitle>
          <DialogDescription>{tc.waiveDescription}</DialogDescription>
        </DialogHeader>
        <div className="space-y-1.5">
          <Label htmlFor="waive-reason">{tc.reason}</Label>
          <Textarea
            id="waive-reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={tc.reasonPlaceholder}
            rows={4}
            maxLength={2000}
          />
          {reason.length > 0 && tooShort && <p className="text-xs text-muted-foreground">{tc.reasonTooShort}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => { setReason(""); onClose() }}>{t.common.cancel}</Button>
          <Button disabled={tooShort || waive.isPending} onClick={() => waive.mutate()}>
            {waive.isPending ? tc.waiving : tc.waive}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
