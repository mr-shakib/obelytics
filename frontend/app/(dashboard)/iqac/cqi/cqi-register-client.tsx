"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, Loader2, Plus, ScanSearch, TrendingDown } from "lucide-react"
import { toast } from "sonner"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { DepartmentPicker } from "@/components/iqac/department-picker"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { CQI_STATUS_META, CqiStatusBadge, formatDate } from "@/components/iqac/badges"
import { CqiItemFormDialog } from "@/components/iqac/cqi-item-form"
import { CqiItemSheet } from "@/components/iqac/cqi-item-sheet"
import { SectionHeader, type DepartmentScope } from "@/components/iqac/structure"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import {
  CQI_SOURCE_LABELS, iqacApi, type CqiCounts, type CqiFilters, type CqiItemInput, type CqiSource,
  type CqiStatus, type PoGapRef,
} from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const ALL = "__all__"

function GapsDialog({ onChoose }: { onChoose: (gap: PoGapRef) => void }) {
  const [open, setOpen] = useState(false)
  const { data: gaps = [], isLoading } = useQuery({
    queryKey: iqacKeys.gapCandidates,
    queryFn: iqacApi.gapCandidates,
    enabled: open,
  })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <TrendingDown /> From attainment gaps
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Program outcomes below target</DialogTitle>
          <DialogDescription>
            PO gaps found by the attainment engine that no open register item addresses yet. Raising
            an item marks the gap as being addressed.
          </DialogDescription>
        </DialogHeader>
        {isLoading ? (
          <div className="h-24 animate-pulse rounded-lg bg-muted" />
        ) : gaps.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            Every PO gap already has an item, or no published results fall below the target.
          </p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {gaps.map((g) => (
              <li key={g.id} className="flex items-center justify-between gap-4 p-3">
                <div className="min-w-0 text-sm">
                  <p className="font-medium">{g.program_name} · {g.po_code} <span className="font-normal text-muted-foreground">· {g.term_name}</span></p>
                  {g.po_title && <p className="truncate text-muted-foreground">{g.po_title}</p>}
                  <p className="tabular-nums text-red-700 dark:text-red-400">{g.attainment_pct}% against {g.threshold_pct}%</p>
                </div>
                <Button size="sm" variant="outline" onClick={() => { setOpen(false); onChoose(g) }}>Raise item</Button>
              </li>
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  )
}

function LifecycleCard({ counts, onPick }: { counts: CqiCounts; onPick: (s: CqiStatus) => void }) {
  const open = counts.identified + counts.planned + counts.implemented
  const reviewed = counts.closed + counts.not_effective_reviews
  const stages: { key: CqiStatus; value: number; dot: string }[] = [
    { key: "IDENTIFIED", value: counts.identified, dot: "bg-amber-500" },
    { key: "PLANNED", value: counts.planned, dot: "bg-sky-500" },
    { key: "IMPLEMENTED", value: counts.implemented, dot: "bg-violet-500" },
    { key: "CLOSED", value: counts.closed, dot: "bg-emerald-500" },
  ]
  return (
    <Card>
      <CardContent className="grid gap-6 pt-6 md:grid-cols-[repeat(4,minmax(0,1fr))_auto]">
        {stages.map((s) => (
          <button key={s.key} type="button" onClick={() => onPick(s.key)}
            className="rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <p className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
              <span className={cn("h-2 w-2 rounded-full", s.dot)} />
              {CQI_STATUS_META[s.key].label}
            </p>
            <p className="mt-1 text-3xl font-semibold tabular-nums">{s.value}</p>
          </button>
        ))}
        <div className="space-y-1 border-t pt-4 text-sm md:border-l md:border-t-0 md:pl-6 md:pt-0">
          <p><span className="font-medium tabular-nums">{open}</span> open
            {counts.overdue > 0 && (
              <span className="text-red-700 dark:text-red-400">, <span className="font-medium tabular-nums">{counts.overdue}</span> overdue</span>
            )}
          </p>
          <p className="text-muted-foreground" title="Effectiveness reviews that found the action worked">
            {reviewed === 0 ? "No effectiveness reviews yet"
              : <>Reviews that found the action worked: <span className="font-medium text-foreground tabular-nums">{Math.round((100 * counts.closed) / reviewed)}%</span></>}
          </p>
          {counts.dropped > 0 && <p className="text-muted-foreground">{counts.dropped} dropped</p>}
        </div>
      </CardContent>
    </Card>
  )
}

/**
 * The IQAC's CQI register: every improvement item from identification to an effective fix.
 * With `scope`, one department's items, inside its department page.
 */
export function CqiRegisterClient({
  initialItem = null,
  scope,
}: { initialItem?: string | null; scope?: DepartmentScope } = {}) {
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const [status, setStatus] = useState<CqiStatus | undefined>()
  const [source, setSource] = useState<CqiSource | undefined>()
  const [pickedDepartment, setDepartmentId] = useState(ALL)
  const departmentId = scope?.departmentId ?? pickedDepartment
  const [mine, setMine] = useState(false)
  const [overdue, setOverdue] = useState(false)
  const [raising, setRaising] = useState(false)
  const [gap, setGap] = useState<PoGapRef | null>(null)
  const [openItem, setOpenItem] = useState<string | null>(initialItem)

  const filters: CqiFilters = { status, source, department_id: departmentId === ALL ? undefined : departmentId, mine, overdue }
  const { data: items = [], isLoading, error } = useQuery({
    queryKey: iqacKeys.cqi(filters),
    queryFn: () => iqacApi.cqiItems(filters),
  })
  const { data: counts } = useQuery({
    queryKey: iqacKeys.cqiCounts(scope?.departmentId),
    queryFn: () => iqacApi.cqiCounts(scope?.departmentId),
  })

  const raise = useMutation({
    mutationFn: (input: CqiItemInput) => iqacApi.raiseCqi(input),
    onSuccess: (item) => {
      toast.success(`${item.ref} raised`)
      setRaising(false)
      setGap(null)
      qc.invalidateQueries({ queryKey: iqacKeys.all })
      setOpenItem(item.id)
    },
  })

  const check = useMutation({
    mutationFn: iqacApi.checkAttainment,
    onSuccess: (r) => {
      toast.success(r.changed ? `${r.changed} item${r.changed === 1 ? "" : "s"} updated from the latest attainment` : "No new attainment to compare with")
      qc.invalidateQueries({ queryKey: iqacKeys.all })
    },
  })

  const filtered = !!status || !!source || pickedDepartment !== ALL || mine || overdue

  return (
    <div className="space-y-6">
      <SectionHeader
        scoped={!!scope}
        title="CQI Register"
        description={scope
          ? "This department's improvement items: the root cause, the action, the evidence it was done, and whether it worked."
          : "Every improvement the institution commits to: the root cause, the action, the evidence it was done, and whether it worked."}
        actions={me?.can_manage_cqi && scope ? (
          <Button size="sm" onClick={() => setRaising(true)}><Plus /> Raise item</Button>
        ) : me?.can_manage_cqi ? (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => check.mutate()} disabled={check.isPending}
              title="Compare items raised from attainment gaps with the latest published PO attainment">
              {check.isPending ? <Loader2 className="animate-spin" /> : <ScanSearch />} Check attainment
            </Button>
            <GapsDialog onChoose={setGap} />
            <Button size="sm" onClick={() => setRaising(true)}><Plus /> Raise item</Button>
          </div>
        ) : undefined}
      />

      {counts && <LifecycleCard counts={counts} onPick={(s) => setStatus(s)} />}

      <div className="flex flex-wrap items-center gap-3">
        <Select value={status ?? ALL} onValueChange={(v) => setStatus(v === ALL || !v ? undefined : (v as CqiStatus))}>
          <SelectTrigger className="w-44">
            <SelectValue>{status ? CQI_STATUS_META[status].label : "Any status"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any status</SelectItem>
            {(Object.keys(CQI_STATUS_META) as CqiStatus[]).map((s) => (
              <SelectItem key={s} value={s}>{CQI_STATUS_META[s].label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={source ?? ALL} onValueChange={(v) => setSource(v === ALL || !v ? undefined : (v as CqiSource))}>
          <SelectTrigger className="w-44">
            <SelectValue>{source ? CQI_SOURCE_LABELS[source] : "Any source"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any source</SelectItem>
            {(Object.keys(CQI_SOURCE_LABELS) as CqiSource[]).map((s) => (
              <SelectItem key={s} value={s}>{CQI_SOURCE_LABELS[s]}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        {!scope && (
          <DepartmentPicker value={departmentId} onChange={setDepartmentId} allValue={ALL} allLabel="Every department" className="w-56" />
        )}
        <Button size="sm" variant={mine ? "default" : "outline"} aria-pressed={mine} onClick={() => setMine((v) => !v)}>
          Mine
        </Button>
        <Button size="sm" variant={overdue ? "default" : "outline"} aria-pressed={overdue} onClick={() => setOverdue((v) => !v)}>
          Overdue only
        </Button>
        {filtered && (
          <Button size="sm" variant="ghost" onClick={() => {
            setStatus(undefined); setSource(undefined); setDepartmentId(ALL); setMine(false); setOverdue(false)
          }}>
            Clear
          </Button>
        )}
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the register</AlertTitle>
          <AlertDescription>{(error as Error).message}</AlertDescription>
        </Alert>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-20">Ref</TableHead>
                <TableHead>Item</TableHead>
                <TableHead className="hidden md:table-cell">Owner</TableHead>
                <TableHead>Due</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <TableRow><TableCell colSpan={5}><div className="h-20 animate-pulse rounded bg-muted" /></TableCell></TableRow>
              ) : items.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={5} className="py-10 text-center text-sm text-muted-foreground">
                    {filtered ? "No items match these filters." : "The register is empty. Raise items from audits, surveys, meetings or attainment gaps."}
                  </TableCell>
                </TableRow>
              ) : (
                items.map((i) => (
                  <TableRow key={i.id} className="cursor-pointer" onClick={() => setOpenItem(i.id)}>
                    <TableCell className="font-mono text-xs text-muted-foreground">{i.ref}</TableCell>
                    <TableCell className="max-w-md whitespace-normal">
                      <button type="button" className="text-left font-medium hover:underline"
                        onClick={(e) => { e.stopPropagation(); setOpenItem(i.id) }}>
                        {i.title}
                      </button>
                      <div className="mt-1 flex flex-wrap items-center gap-1">
                        <span className="text-xs text-muted-foreground">{CQI_SOURCE_LABELS[i.source]}</span>
                        {i.criteria.slice(0, 3).map((c) => (
                          <Badge key={c.id} variant="secondary" className="font-mono font-normal" title={c.title}>{c.code}</Badge>
                        ))}
                        {i.criteria.length > 3 && <Badge variant="secondary" className="font-normal">+{i.criteria.length - 3}</Badge>}
                      </div>
                    </TableCell>
                    <TableCell className="hidden md:table-cell text-sm">
                      {i.owner_name ?? <span className="text-amber-700 dark:text-amber-400">Unassigned</span>}
                      <p className="text-xs text-muted-foreground">{i.department_name ?? "Institution-wide"}</p>
                    </TableCell>
                    <TableCell className={cn("whitespace-nowrap text-sm", i.overdue && "font-medium text-red-700 dark:text-red-400")}>
                      {i.due_date ? formatDate(i.due_date) : <span className="text-muted-foreground">Not set</span>}
                    </TableCell>
                    <TableCell><CqiStatusBadge status={i.status} overdue={i.overdue} cycle={i.cycle} /></TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>
      )}

      {(raising || gap) && (
        <CqiItemFormDialog
          key={gap?.id ?? "new"}
          open
          onOpenChange={(v) => { if (!v) { setRaising(false); setGap(null) } }}
          gap={gap ?? undefined}
          defaultDepartmentId={scope?.departmentId}
          saving={raise.isPending}
          onSave={(input) => raise.mutate(input)}
        />
      )}
      <CqiItemSheet itemId={openItem} onClose={() => setOpenItem(null)} />
    </div>
  )
}
