"use client"

import Link from "next/link"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, ChevronRight, FileText, Library, Loader2, Pencil } from "lucide-react"
import { toast } from "sonner"
import { PageHeader } from "@/components/shared/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { ActivityStatusBadge, COVERAGE_META, CoverageBadge, EvidenceStatusBadge, ExpiryBadge, formatDate } from "@/components/iqac/badges"
import { EvidenceUploadDialog } from "@/components/iqac/evidence-upload-dialog"
import { iqacKeys, useIqacDepartments, useIqacMe } from "@/components/iqac/use-iqac"
import { iqacApi, type CoverageStatus, type FrameworkDetail, type IqacCriterion, type IqacStandard } from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const ALL = "__all__"
const ORDER: CoverageStatus[] = ["MET", "PARTIAL", "PENDING", "EXPIRED", "MISSING"]
const BAR: Record<CoverageStatus, string> = {
  MET: "bg-emerald-500",
  PARTIAL: "bg-amber-400",
  PENDING: "bg-sky-500",
  EXPIRED: "bg-amber-600",
  MISSING: "bg-red-400",
}

function coverageTally(fw: FrameworkDetail): Record<CoverageStatus, number> {
  return { MET: fw.met, PARTIAL: fw.partial, PENDING: fw.pending, EXPIRED: fw.expired, MISSING: fw.missing }
}

function ReadinessCard({ fw }: { fw: FrameworkDetail }) {
  const tally = coverageTally(fw)
  return (
    <Card>
      <CardContent className="flex flex-col gap-5 pt-6 md:flex-row md:items-center">
        <div className="md:w-48 shrink-0">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Evidence readiness</p>
          <p className="mt-1 text-4xl font-semibold tabular-nums">{fw.readiness_pct}%</p>
          <p className="text-sm text-muted-foreground">
            {fw.met} of {fw.criteria} criteria met
          </p>
          {fw.unplanned_gaps > 0 && (
            <Link href="/iqac/plan" className="mt-1 block text-xs text-amber-700 hover:underline dark:text-amber-400">
              {fw.unplanned_gaps} gap{fw.unplanned_gaps === 1 ? "" : "s"} with no activity planned
            </Link>
          )}
        </div>
        <div className="flex-1 space-y-3">
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
            {ORDER.map((s) =>
              tally[s] ? (
                <div
                  key={s}
                  className={BAR[s]}
                  style={{ width: `${(100 * tally[s]) / Math.max(fw.criteria, 1)}%` }}
                  title={`${COVERAGE_META[s].label}: ${tally[s]}`}
                />
              ) : null,
            )}
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
            {ORDER.map((s) => (
              <span key={s} className="flex items-center gap-1.5">
                <span className={cn("h-2.5 w-2.5 rounded-full", BAR[s])} />
                {COVERAGE_META[s].label}
                <span className="font-medium tabular-nums">{tally[s]}</span>
              </span>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

function StandardCard({
  standard,
  onlyGaps,
  onOpen,
}: {
  standard: IqacStandard
  onlyGaps: boolean
  onOpen: (c: IqacCriterion) => void
}) {
  const criteria = onlyGaps ? standard.criteria.filter((c) => c.coverage !== "MET") : standard.criteria
  if (onlyGaps && criteria.length === 0) return null
  const pct = standard.total ? (100 * standard.met) / standard.total : 0
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0 pb-3">
        <CardTitle className="text-base">
          <span className="text-muted-foreground">Standard {standard.code}</span> · {standard.title}
        </CardTitle>
        <div className="flex items-center gap-3 shrink-0">
          <div className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-muted sm:block">
            <div className="h-full bg-emerald-500" style={{ width: `${pct}%` }} />
          </div>
          <span className="text-sm tabular-nums text-muted-foreground">
            {standard.met}/{standard.total} met
          </span>
        </div>
      </CardHeader>
      <CardContent className="p-0">
        <ul className="divide-y border-t">
          {criteria.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                onClick={() => onOpen(c)}
                className="flex w-full items-start gap-3 px-6 py-3 text-left hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
              >
                <span className="w-12 shrink-0 pt-0.5 font-mono text-xs text-muted-foreground">{c.code}</span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm">{c.title}</span>
                  {c.guidance && (
                    <span className="mt-0.5 block text-xs text-muted-foreground">Evidence: {c.guidance}</span>
                  )}
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  <span className="hidden text-xs tabular-nums text-muted-foreground sm:inline">
                    {c.counts.verified}/{c.min_evidence} verified
                    {c.counts.pending ? ` · ${c.counts.pending} in review` : ""}
                    {c.coverage !== "MET" && c.planned ? ` · ${c.planned} planned` : ""}
                  </span>
                  <CoverageBadge status={c.coverage} />
                  <ChevronRight className="h-4 w-4 text-muted-foreground" />
                </span>
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

function CriterionEditor({ criterion, onDone }: { criterion: IqacCriterion; onDone: () => void }) {
  const qc = useQueryClient()
  const [title, setTitle] = useState(criterion.title)
  const [guidance, setGuidance] = useState(criterion.guidance ?? "")
  const [minEvidence, setMinEvidence] = useState(String(criterion.min_evidence))
  const save = useMutation({
    mutationFn: () =>
      iqacApi.updateCriterion(criterion.id, {
        title: title.trim(),
        guidance: guidance.trim() || null,
        min_evidence: Math.max(1, Number(minEvidence) || 1),
      }),
    onSuccess: () => {
      toast.success("Criterion saved")
      qc.invalidateQueries({ queryKey: iqacKeys.all })
      onDone()
    },
  })
  return (
    <div className="space-y-3 rounded-lg border p-3">
      <div className="space-y-1.5">
        <Label htmlFor="crit-title">Wording</Label>
        <Textarea id="crit-title" rows={2} value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="crit-guidance">Typical evidence</Label>
        <Textarea id="crit-guidance" rows={2} value={guidance} onChange={(e) => setGuidance(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="crit-min">Verified documents needed</Label>
        <Input id="crit-min" type="number" min={1} max={20} className="w-24" value={minEvidence}
          onChange={(e) => setMinEvidence(e.target.value)} />
      </div>
      <div className="flex gap-2">
        <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending || !title.trim()}>
          {save.isPending && <Loader2 className="animate-spin" />}
          Save
        </Button>
        <Button size="sm" variant="outline" onClick={onDone}>Cancel</Button>
      </div>
    </div>
  )
}

function CriterionSheet({
  criterion,
  standard,
  canManage,
  onClose,
}: {
  criterion: IqacCriterion | null
  standard: IqacStandard | undefined
  canManage: boolean
  onClose: () => void
}) {
  const [editing, setEditing] = useState(false)
  const { data: evidence = [], isLoading } = useQuery({
    queryKey: iqacKeys.evidence({ criterion_id: criterion?.id }),
    queryFn: () => iqacApi.evidence({ criterion_id: criterion!.id }),
    enabled: !!criterion,
  })
  const { data: activities = [] } = useQuery({
    queryKey: iqacKeys.criterionActivities(criterion?.id ?? ""),
    queryFn: () => iqacApi.criterionActivities(criterion!.id),
    enabled: !!criterion,
  })
  return (
    <Sheet open={!!criterion} onOpenChange={(v) => { if (!v) { setEditing(false); onClose() } }}>
      <SheetContent className="w-full sm:max-w-lg overflow-y-auto">
        {criterion && (
          <>
            <SheetHeader>
              <p className="text-xs text-muted-foreground">
                Standard {standard?.code} · {standard?.title}
              </p>
              <SheetTitle className="leading-snug">
                {criterion.code} {criterion.title}
              </SheetTitle>
              <SheetDescription>{COVERAGE_META[criterion.coverage].hint}.</SheetDescription>
            </SheetHeader>
            <div className="space-y-5 px-4 pb-6">
              <div className="flex flex-wrap items-center gap-2">
                <CoverageBadge status={criterion.coverage} />
                <span className="text-sm text-muted-foreground">
                  {criterion.counts.verified} of {criterion.min_evidence} verified document
                  {criterion.min_evidence === 1 ? "" : "s"} needed
                </span>
              </div>

              {editing ? (
                <CriterionEditor criterion={criterion} onDone={() => setEditing(false)} />
              ) : (
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-medium">Typical evidence</p>
                    {canManage && (
                      <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
                        <Pencil /> Edit
                      </Button>
                    )}
                  </div>
                  <p className="text-sm text-muted-foreground">{criterion.guidance ?? "Not described."}</p>
                </div>
              )}

              <div className="space-y-2">
                <p className="text-sm font-medium">Planned work</p>
                {activities.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No activity in the work plan addresses this criterion.{" "}
                    <Link href="/iqac/plan" className="underline">Open the work plan</Link>
                  </p>
                ) : (
                  <ul className="divide-y rounded-lg border">
                    {activities.map((a) => (
                      <li key={a.id} className="flex items-start justify-between gap-3 p-3">
                        <span className="min-w-0">
                          <span className="block text-sm">{a.title}</span>
                          <span className="block text-xs text-muted-foreground">
                            {a.owner_name ?? "Unassigned"} · due {formatDate(a.due_date)}
                          </span>
                        </span>
                        <ActivityStatusBadge status={a.status} overdue={a.overdue} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-medium">Linked evidence</p>
                  <EvidenceUploadDialog criterionIds={[criterion.id]} label="Upload for this criterion" variant="outline" />
                </div>
                {isLoading ? (
                  <div className="h-16 animate-pulse rounded-lg bg-muted" />
                ) : evidence.length === 0 ? (
                  <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                    No documents linked yet.
                  </p>
                ) : (
                  <ul className="divide-y rounded-lg border">
                    {evidence.map((doc) => (
                      <li key={doc.id}>
                        <Link href={`/iqac/evidence/${doc.id}`} className="flex items-start gap-3 p-3 hover:bg-muted/50">
                          <FileText className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium">{doc.title}</span>
                            <span className="block text-xs text-muted-foreground">
                              {doc.department_name ?? "Institution-wide"}
                              {doc.academic_year ? ` · ${doc.academic_year}` : ""} · v{doc.current_version}
                            </span>
                          </span>
                          <span className="flex shrink-0 flex-col items-end gap-1">
                            <EvidenceStatusBadge status={doc.status} />
                            <ExpiryBadge expiry={doc.expiry} validUntil={doc.valid_until} />
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}

function InstallBac() {
  const qc = useQueryClient()
  const install = useMutation({
    mutationFn: iqacApi.installBac,
    onSuccess: () => {
      toast.success("BAC standards installed")
      qc.invalidateQueries({ queryKey: iqacKeys.all })
    },
  })
  return (
    <Button onClick={() => install.mutate()} disabled={install.isPending}>
      {install.isPending ? <Loader2 className="animate-spin" /> : <Library />}
      Install the BAC standards
    </Button>
  )
}

/** The IQAC's view of a quality framework: which criteria have verified evidence. */
export function StandardsClient() {
  const { data: me } = useIqacMe()
  const { data: departments = [] } = useIqacDepartments()
  const [departmentId, setDepartmentId] = useState(ALL)
  const [chosenFramework, setChosenFramework] = useState<string | null>(null)
  const [onlyGaps, setOnlyGaps] = useState(false)
  const [openCriterionId, setOpenCriterionId] = useState<string | null>(null)
  const dept = departmentId === ALL ? undefined : departmentId

  const { data: frameworks = [], isLoading: loadingList, error: listError } = useQuery({
    queryKey: iqacKeys.frameworks(dept),
    queryFn: () => iqacApi.frameworks(dept),
  })
  const frameworkId = chosenFramework ?? frameworks.find((f) => f.code === "BAC")?.id ?? frameworks[0]?.id
  const { data: fw, isLoading: loadingDetail } = useQuery({
    queryKey: iqacKeys.framework(frameworkId ?? "", dept),
    queryFn: () => iqacApi.framework(frameworkId!, dept),
    enabled: !!frameworkId,
  })

  const allCriteria = fw?.standard_list.flatMap((s) => s.criteria) ?? []
  const openCriterion = allCriteria.find((c) => c.id === openCriterionId) ?? null
  const openStandard = fw?.standard_list.find((s) => s.id === openCriterion?.standard_id)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Quality Standards"
        description="Each accreditation criterion and whether it has verified, current evidence."
        actions={
          <>
            <Link href="/iqac/evidence">
              <Button size="sm" variant="outline"><FileText /> Evidence vault</Button>
            </Link>
            {fw && <EvidenceUploadDialog />}
          </>
        }
      />

      {loadingList ? (
        <div className="h-32 animate-pulse rounded-lg bg-muted" />
      ) : listError ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the standards</AlertTitle>
          <AlertDescription>{(listError as Error).message}</AlertDescription>
        </Alert>
      ) : frameworks.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-start gap-3 pt-6">
            <p className="font-medium">No quality framework yet</p>
            <p className="text-sm text-muted-foreground max-w-2xl">
              Install the Bangladesh Accreditation Council&apos;s ten standards and their criteria to
              start collecting evidence against them. The installed copy can be edited to match the
              current BAC manual.
            </p>
            {me?.can_manage_framework ? (
              <InstallBac />
            ) : (
              <p className="text-sm text-muted-foreground">Ask the IQAC Director to install it.</p>
            )}
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3">
            {frameworks.length > 1 && (
              <div className="space-y-1">
                <Label className="text-xs text-muted-foreground">Framework</Label>
                <Select value={frameworkId} onValueChange={(v) => v && setChosenFramework(v as string)}>
                  <SelectTrigger className="w-64">
                    <SelectValue>{frameworks.find((f) => f.id === frameworkId)?.name}</SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {frameworks.map((f) => (
                      <SelectItem key={f.id} value={f.id}>{f.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
            <div className="space-y-1">
              <Label className="text-xs text-muted-foreground">Department</Label>
              <Select value={departmentId} onValueChange={(v) => v && setDepartmentId(v as string)}>
                <SelectTrigger className="w-64">
                  <SelectValue>
                    {departmentId === ALL ? "Whole institution" : departments.find((d) => d.id === departmentId)?.name}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>Whole institution</SelectItem>
                  {departments.map((d) => (
                    <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button
              size="sm"
              variant={onlyGaps ? "default" : "outline"}
              onClick={() => setOnlyGaps((v) => !v)}
              aria-pressed={onlyGaps}
            >
              {onlyGaps ? "Showing criteria that need evidence" : "Show only criteria that need evidence"}
            </Button>
          </div>

          {loadingDetail || !fw ? (
            <div className="h-32 animate-pulse rounded-lg bg-muted" />
          ) : (
            <>
              <ReadinessCard fw={fw} />
              {dept && (
                <p className="text-sm text-muted-foreground">
                  Counting this department&apos;s documents and institution-wide ones.
                </p>
              )}
              {fw.description && <p className="text-xs text-muted-foreground">{fw.description}</p>}
              <div className="space-y-4">
                {fw.standard_list.map((s) => (
                  <StandardCard key={s.id} standard={s} onlyGaps={onlyGaps} onOpen={(c) => setOpenCriterionId(c.id)} />
                ))}
                {onlyGaps && fw.met === fw.criteria && (
                  <p className="text-sm text-muted-foreground">Every criterion is met.</p>
                )}
              </div>
            </>
          )}
        </>
      )}

      <CriterionSheet
        criterion={openCriterion}
        standard={openStandard}
        canManage={!!me?.can_manage_framework}
        onClose={() => setOpenCriterionId(null)}
      />
    </div>
  )
}
