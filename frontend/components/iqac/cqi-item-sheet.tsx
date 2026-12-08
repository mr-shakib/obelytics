"use client"

import Link from "next/link"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Ban, Check, CheckCircle2, Loader2, Paperclip, Pencil, RotateCcw, XCircle } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { MultiCombobox } from "@/components/ui/multi-combobox"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { CQI_STATUS_META, CqiStatusBadge, EvidenceStatusBadge, formatDate } from "@/components/iqac/badges"
import { CqiItemFormDialog } from "@/components/iqac/cqi-item-form"
import { EvidenceUploadDialog } from "@/components/iqac/evidence-upload-dialog"
import { iqacKeys } from "@/components/iqac/use-iqac"
import {
  CQI_SOURCE_LABELS, iqacApi, type AttainmentCheck, type CqiItemDetail, type CqiItemInput, type CqiStatus,
} from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const ACTIONS: Record<string, string> = {
  IQAC_CQI_RAISED: "Raised",
  IQAC_CQI_UPDATED: "Edited",
  IQAC_CQI_PLANNED: "Planned the action",
  IQAC_CQI_EVIDENCE: "Changed the evidence",
  IQAC_CQI_IMPLEMENTED: "Reported the action done",
  IQAC_CQI_EFFECTIVE: "Reviewed: effective",
  IQAC_CQI_NOT_EFFECTIVE: "Reviewed: not effective",
  IQAC_CQI_DROPPED: "Dropped",
  IQAC_CQI_ATTAINMENT_CHECK: "Attainment checked automatically",
}

const VERDICT: Record<AttainmentCheck["verdict"], { label: string; className: string }> = {
  MET: { label: "Now above the target", className: "border-emerald-200 bg-emerald-50 dark:border-emerald-900 dark:bg-emerald-950/30" },
  IMPROVED: { label: "Improved, still below the target", className: "border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/30" },
  NOT_IMPROVED: { label: "Not improved", className: "border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/30" },
}

function AttainmentCheckCard({ check, po }: { check: AttainmentCheck; po: string }) {
  const meta = VERDICT[check.verdict]
  return (
    <div className={cn("space-y-1 rounded-lg border p-3 text-sm", meta.className)}>
      <p className="font-medium">Attainment check: {meta.label}</p>
      <p className="tabular-nums">
        {po} {check.baseline_pct != null ? `${check.baseline_pct}% → ` : ""}{check.attainment_pct}%
        {check.term_name ? ` in ${check.term_name}` : ""}, target {check.target_pct}%
      </p>
      <p className="text-xs text-muted-foreground">
        Checked automatically when results were published. Advisory: the IQAC decides whether the action worked.
      </p>
    </div>
  )
}

function historyLine(h: CqiItemDetail["history"][number]) {
  const d = h.detail ?? {}
  if (h.action === "IQAC_CQI_EVIDENCE") {
    const added = (d.added as string[] | undefined) ?? []
    return added.length ? `attached ${added.join(", ")}` : null
  }
  if (h.action === "IQAC_CQI_RAISED" && d.meeting) return `at ${d.meeting as string}`
  if (h.action === "IQAC_CQI_ATTAINMENT_CHECK") {
    return `${d.term as string}: ${d.attainment_pct as number}% against ${d.target_pct as number}% (${String(d.verdict).replace("_", " ").toLowerCase()})`
  }
  if (h.action === "IQAC_CQI_PLANNED" && d.cycle && (d.cycle as number) > 1) return `cycle ${d.cycle as number}`
  return (d.note as string | undefined) ?? (d.reason as string | undefined) ?? null
}

const STEPS: { key: CqiStatus; label: string }[] = [
  { key: "IDENTIFIED", label: "Identified" },
  { key: "PLANNED", label: "Action planned" },
  { key: "IMPLEMENTED", label: "Implemented" },
  { key: "CLOSED", label: "Effective" },
]

function Stepper({ status }: { status: CqiStatus }) {
  if (status === "DROPPED") return null
  const at = STEPS.findIndex((s) => s.key === status)
  return (
    <ol className="flex items-center gap-1 text-xs">
      {STEPS.map((s, i) => (
        <li key={s.key} className="flex flex-1 items-center gap-1">
          <span className={cn(
            "flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] font-medium",
            i < at || status === "CLOSED" ? "border-emerald-500 bg-emerald-500 text-white"
              : i === at ? "border-primary text-primary" : "text-muted-foreground",
          )}>
            {i < at || status === "CLOSED" ? <Check className="h-3 w-3" /> : i + 1}
          </span>
          <span className={cn("truncate", i === at ? "font-medium" : "text-muted-foreground")}>{s.label}</span>
          {i < STEPS.length - 1 && <span className="mx-1 h-px flex-1 bg-border" />}
        </li>
      ))}
    </ol>
  )
}

function PlanForm({ item, onSaved }: { item: CqiItemDetail; onSaved: (i: CqiItemDetail) => void }) {
  // Reviewed as not effective since the action was last planned (history is newest first).
  const lastReview = item.history.findIndex((h) => h.action === "IQAC_CQI_NOT_EFFECTIVE")
  const lastPlan = item.history.findIndex((h) => h.action === "IQAC_CQI_PLANNED")
  const fresh = lastReview !== -1 && lastReview < lastPlan
  const [rootCause, setRootCause] = useState(item.root_cause ?? "")
  const [action, setAction] = useState(item.action_plan ?? "")
  const [due, setDue] = useState(item.due_date ?? "")
  const save = useMutation({
    mutationFn: () => iqacApi.planCqi(item.id, { root_cause: rootCause.trim(), action_plan: action.trim(), due_date: due || null }),
    onSuccess: (i) => { toast.success("Action planned"); onSaved(i) },
  })
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <p className="text-sm font-medium">
        {item.status === "IDENTIFIED" ? "Find the root cause and plan the action" : "Root cause and action"}
      </p>
      {fresh && (
        <p className="text-xs text-amber-700 dark:text-amber-400">
          The last action didn&apos;t work. Revisit the root cause and plan a new action.
        </p>
      )}
      <div className="space-y-1">
        <Label htmlFor="cqi-root" className="text-xs">Root cause</Label>
        <Textarea id="cqi-root" rows={2} value={rootCause} onChange={(e) => setRootCause(e.target.value)}
          placeholder="Why does the problem happen?" />
      </div>
      <div className="space-y-1">
        <Label htmlFor="cqi-action" className="text-xs">Corrective action</Label>
        <Textarea id="cqi-action" rows={2} value={action} onChange={(e) => setAction(e.target.value)}
          placeholder="What will be done, and by whom" />
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <Label htmlFor="cqi-plan-due" className="text-xs">Due</Label>
          <Input id="cqi-plan-due" type="date" className="w-44" value={due} onChange={(e) => setDue(e.target.value)} />
        </div>
        <Button size="sm" onClick={() => save.mutate()}
          disabled={save.isPending || rootCause.trim().length < 5 || action.trim().length < 5 || !due}>
          {save.isPending && <Loader2 className="animate-spin" />}
          Save plan
        </Button>
      </div>
    </div>
  )
}

function EvidencePicker({ item, onSaved }: { item: CqiItemDetail; onSaved: (i: CqiItemDetail) => void }) {
  const [editing, setEditing] = useState(false)
  const [chosen, setChosen] = useState<string[]>([])
  const { data: docs = [] } = useQuery({
    queryKey: iqacKeys.evidence({ picker: true }),
    queryFn: () => iqacApi.evidence(),
    enabled: editing,
  })
  const save = useMutation({
    mutationFn: (ids: string[]) => iqacApi.setCqiEvidence(item.id, ids),
    onSuccess: (i) => { toast.success("Evidence saved"); setEditing(false); onSaved(i) },
  })
  if (!editing) {
    return (
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={() => { setChosen(item.evidence.map((d) => d.id)); setEditing(true) }}>
          <Paperclip /> Attach from the vault
        </Button>
        <EvidenceUploadDialog
          label="Upload new"
          variant="outline"
          criterionIds={item.criteria.map((c) => c.id)}
          onUploaded={(doc) => save.mutate([...item.evidence.map((d) => d.id), doc.id])}
        />
      </div>
    )
  }
  return (
    <div className="space-y-2">
      <MultiCombobox
        options={docs.map((d) => ({ value: d.id, label: d.title }))}
        values={chosen}
        onValuesChange={setChosen}
        placeholder="Choose documents"
        searchPlaceholder="Search the vault"
        triggerClassName="w-full"
      />
      <div className="flex gap-2">
        <Button size="sm" onClick={() => save.mutate(chosen)} disabled={save.isPending}>
          {save.isPending && <Loader2 className="animate-spin" />}
          Save
        </Button>
        <Button size="sm" variant="outline" onClick={() => setEditing(false)}>Cancel</Button>
      </div>
    </div>
  )
}

function ImplementedForm({ item, onSaved }: { item: CqiItemDetail; onSaved: (i: CqiItemDetail) => void }) {
  const [note, setNote] = useState("")
  const save = useMutation({
    mutationFn: () => iqacApi.cqiImplemented(item.id, note.trim() || undefined),
    onSuccess: (i) => { toast.success("Sent to the IQAC for review"); onSaved(i) },
  })
  const noProof = item.evidence.length === 0
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <p className="text-sm font-medium">Action carried out?</p>
      <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What was done (optional)" />
      {noProof && (
        <p className="text-xs text-amber-700 dark:text-amber-400">Attach the evidence that the action was carried out first.</p>
      )}
      <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending || noProof}>
        {save.isPending ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
        Report implemented
      </Button>
    </div>
  )
}

function ReviewForm({ item, onSaved }: { item: CqiItemDetail; onSaved: (i: CqiItemDetail) => void }) {
  const [note, setNote] = useState("")
  const review = useMutation({
    mutationFn: (effective: boolean) => iqacApi.reviewCqi(item.id, effective, note.trim()),
    onSuccess: (i) => {
      toast.success(i.status === "CLOSED" ? "Closed as effective" : "Sent back for another action")
      onSaved(i)
    },
  })
  const short = note.trim().length < 5
  return (
    <div className="space-y-2 rounded-lg border border-violet-200 bg-violet-50/40 p-3 dark:border-violet-900 dark:bg-violet-950/20">
      <p className="text-sm font-medium">Did the action work?</p>
      <p className="text-xs text-muted-foreground">
        Check the evidence and the result. Not effective sends the item back to its owner for a new root cause and action.
      </p>
      <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)}
        placeholder="What you checked, e.g. spot check of 10 course files in week 14" />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => review.mutate(true)} disabled={review.isPending || short}>
          <CheckCircle2 /> Effective, close it
        </Button>
        <Button size="sm" variant="outline" onClick={() => review.mutate(false)} disabled={review.isPending || short}>
          <RotateCcw /> Not effective
        </Button>
      </div>
    </div>
  )
}

interface Props {
  itemId: string | null
  onClose: () => void
}

/** One register item through its lifecycle: plan, evidence, implementation, review. */
export function CqiItemSheet({ itemId, onClose }: Props) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const { data: item } = useQuery({
    queryKey: iqacKeys.cqiItem(itemId ?? ""),
    queryFn: () => iqacApi.cqiItem(itemId!),
    enabled: !!itemId,
  })
  const refresh = (i?: CqiItemDetail) => {
    if (i) qc.setQueryData(iqacKeys.cqiItem(i.id), i)
    qc.invalidateQueries({ queryKey: iqacKeys.all })
  }
  const update = useMutation({
    mutationFn: (input: CqiItemInput) => iqacApi.updateCqi(itemId!, input),
    onSuccess: (i) => { toast.success("Item saved"); setEditing(false); refresh(i) },
  })
  const drop = useMutation({
    mutationFn: (reason: string) => iqacApi.dropCqi(itemId!, reason),
    onSuccess: (i) => { toast.success("Item dropped"); refresh(i) },
  })

  return (
    <Sheet open={!!itemId} onOpenChange={(v) => { if (!v) onClose() }}>
      <SheetContent className="w-full sm:max-w-lg overflow-y-auto">
        {!item ? (
          <div className="m-4 h-40 animate-pulse rounded-lg bg-muted" />
        ) : (
          <>
            <SheetHeader>
              <p className="font-mono text-xs text-muted-foreground">{item.ref} · {CQI_SOURCE_LABELS[item.source]}</p>
              <SheetTitle className="pr-6 leading-snug">{item.title}</SheetTitle>
              <SheetDescription>
                {item.owner_name ?? "No owner yet"} · {item.department_name ?? "Institution-wide"}
                {item.due_date ? ` · due ${formatDate(item.due_date)}` : ""}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-5 px-4 pb-6">
              <div className="flex flex-wrap items-center gap-2">
                <CqiStatusBadge status={item.status} overdue={item.overdue} cycle={item.cycle} />
                {item.can_manage && (
                  <>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(true)}><Pencil /> Edit</Button>
                    <Button size="sm" variant="ghost" disabled={drop.isPending} onClick={() => {
                      const reason = window.prompt("Why drop this item?")
                      if (reason && reason.trim().length >= 5) drop.mutate(reason.trim())
                      else if (reason !== null) toast.error("Give a reason of at least 5 characters")
                    }}>
                      <Ban /> Drop
                    </Button>
                  </>
                )}
              </div>
              <Stepper status={item.status} />

              {item.description && <p className="text-sm text-muted-foreground whitespace-pre-line">{item.description}</p>}
              {item.po_gap && (
                <div className="rounded-lg border bg-muted/40 p-3 text-sm">
                  <p className="font-medium">{item.po_gap.program_name} · {item.po_gap.term_name} · {item.po_gap.po_code}</p>
                  <p className="tabular-nums text-muted-foreground">
                    {item.po_gap.attainment_pct}% attained, target {item.po_gap.threshold_pct}% · gap {item.po_gap.status.toLowerCase()}
                  </p>
                </div>
              )}
              {item.attainment_check && item.po_gap && (
                <AttainmentCheckCard check={item.attainment_check} po={item.po_gap.po_code} />
              )}
              {item.meeting_id && (
                <p className="text-sm">
                  Decided at{" "}
                  <Link href={`/iqac/meetings/${item.meeting_id}`} className="font-medium underline-offset-4 hover:underline">
                    {item.meeting_title}
                  </Link>
                </p>
              )}

              {item.status === "DROPPED" && item.review_note && (
                <div className="rounded-lg bg-muted/50 p-3 text-sm"><span className="font-medium">Dropped: </span>{item.review_note}</div>
              )}
              {item.effectiveness && item.status !== "DROPPED" && (
                <div className={cn("flex gap-2 rounded-lg p-3 text-sm",
                  item.effectiveness === "EFFECTIVE" ? "bg-emerald-50 dark:bg-emerald-950/30" : "bg-amber-50 dark:bg-amber-950/30")}>
                  {item.effectiveness === "EFFECTIVE" ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                    : <XCircle className="h-4 w-4 shrink-0 text-amber-600" />}
                  <div>
                    <p className="font-medium">
                      {item.effectiveness === "EFFECTIVE" ? "Effective" : `Cycle ${item.cycle - 1} not effective`}
                      {item.reviewed_by_name ? `, reviewed by ${item.reviewed_by_name}` : ""}
                    </p>
                    {item.review_note && <p className="text-muted-foreground">{item.review_note}</p>}
                  </div>
                </div>
              )}

              {item.can_work ? (
                <PlanForm key={`${item.status}-${item.cycle}-${item.updated_at}`} item={item} onSaved={refresh} />
              ) : item.root_cause ? (
                <div className="space-y-2 text-sm">
                  <div><Label className="text-xs text-muted-foreground">Root cause</Label><p>{item.root_cause}</p></div>
                  <div><Label className="text-xs text-muted-foreground">Corrective action</Label><p>{item.action_plan}</p></div>
                  {item.implementation_note && (
                    <div><Label className="text-xs text-muted-foreground">What was done</Label><p>{item.implementation_note}</p></div>
                  )}
                </div>
              ) : null}

              {(item.status !== "IDENTIFIED" || item.evidence.length > 0) && (
                <div className="space-y-2">
                  <Label>Evidence the action was carried out</Label>
                  {item.evidence.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Nothing attached yet.</p>
                  ) : (
                    <ul className="divide-y rounded-lg border">
                      {item.evidence.map((d) => (
                        <li key={d.id}>
                          <Link href={`/iqac/evidence/${d.id}`} className="flex items-center justify-between gap-3 p-2.5 text-sm hover:bg-muted/50">
                            <span className="truncate">{d.title}</span>
                            <EvidenceStatusBadge status={d.status} />
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                  {item.can_work && item.status === "PLANNED" && <EvidencePicker item={item} onSaved={refresh} />}
                </div>
              )}

              {item.can_work && item.status === "PLANNED" && <ImplementedForm item={item} onSaved={refresh} />}
              {item.can_manage && item.status === "IMPLEMENTED" && (
                <ReviewForm key={item.updated_at} item={item} onSaved={refresh} />
              )}
              {!item.can_manage && item.status === "IMPLEMENTED" && (
                <p className="text-sm text-muted-foreground">{CQI_STATUS_META.IMPLEMENTED.hint}.</p>
              )}

              <div className="space-y-2">
                <Label>Criteria it affects</Label>
                {item.criteria.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No criteria chosen.</p>
                ) : (
                  <ul className="space-y-1.5">
                    {item.criteria.map((c) => (
                      <li key={c.id} className="flex gap-3 text-sm">
                        <span className="w-12 shrink-0 pt-0.5 font-mono text-xs text-muted-foreground">{c.code}</span>
                        <span>{c.title}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-2">
                <Label>History</Label>
                <ol className="space-y-2.5">
                  {item.history.map((h, i) => {
                    const line = historyLine(h)
                    return (
                      <li key={i} className="text-sm">
                        <span className="font-medium">{ACTIONS[h.action] ?? h.action}</span>
                        {h.actor_name && <span className="text-muted-foreground"> by {h.actor_name}</span>}
                        {line && <p className="text-xs text-muted-foreground">{line}</p>}
                        <p className="text-xs text-muted-foreground">{new Date(h.created_at).toLocaleString()}</p>
                      </li>
                    )
                  })}
                </ol>
              </div>
            </div>
            {editing && (
              <CqiItemFormDialog
                open={editing}
                onOpenChange={setEditing}
                item={item}
                saving={update.isPending}
                onSave={(input) => update.mutate(input)}
              />
            )}
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
