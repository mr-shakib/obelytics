"use client"

import Link from "next/link"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Loader2, Paperclip, Pencil, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { MultiCombobox } from "@/components/ui/multi-combobox"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { ACTIVITY_STATUS_META, ActivityStatusBadge, EvidenceStatusBadge, formatDate } from "@/components/iqac/badges"
import { EvidenceUploadDialog } from "@/components/iqac/evidence-upload-dialog"
import { iqacKeys } from "@/components/iqac/use-iqac"
import { iqacApi, type ActivityDetail, type ActivityInput, type ActivityStatus, type PlanStatus } from "@/lib/api/iqac"
import { ActivityFormDialog } from "./activity-form"

const ACTIONS: Record<string, string> = {
  IQAC_ACTIVITY_ADDED: "Added to the plan",
  IQAC_ACTIVITY_UPDATED: "Edited",
  IQAC_ACTIVITY_PROGRESS: "Reported progress",
  IQAC_ACTIVITY_EVIDENCE: "Changed the evidence",
}

function historyLine(h: ActivityDetail["history"][number]) {
  const d = h.detail ?? {}
  if (h.action === "IQAC_ACTIVITY_PROGRESS") {
    const to = h.after_status ? ACTIVITY_STATUS_META[h.after_status as ActivityStatus]?.label : null
    return [to, d.note as string | undefined].filter(Boolean).join(" · ")
  }
  if (h.action === "IQAC_ACTIVITY_EVIDENCE") {
    const added = (d.added as string[] | undefined) ?? []
    const removed = (d.removed as string[] | undefined) ?? []
    return [added.length ? `attached ${added.join(", ")}` : "", removed.length ? `removed ${removed.join(", ")}` : ""]
      .filter(Boolean).join("; ")
  }
  return null
}

function ProgressForm({ activity, onSaved }: { activity: ActivityDetail; onSaved: (a: ActivityDetail) => void }) {
  const [status, setStatus] = useState<ActivityStatus>(activity.status)
  const [note, setNote] = useState(activity.progress_note ?? "")
  const save = useMutation({
    mutationFn: () => iqacApi.progress(activity.id, status, note.trim() || undefined),
    onSuccess: (a) => { toast.success("Progress saved"); onSaved(a) },
  })
  const needsProof = status === "DONE" && activity.evidence.length === 0
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <p className="text-sm font-medium">Report progress</p>
      <Select value={status} onValueChange={(v) => v && setStatus(v as ActivityStatus)}>
        <SelectTrigger className="w-48">
          <SelectValue>{ACTIVITY_STATUS_META[status].label}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          {(Object.keys(ACTIVITY_STATUS_META) as ActivityStatus[]).map((s) => (
            <SelectItem key={s} value={s}>{ACTIVITY_STATUS_META[s].label}</SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)}
        placeholder={status === "CANCELLED" ? "Why is it cancelled?" : "What has been done so far"} />
      {needsProof && (
        <p className="text-xs text-amber-700 dark:text-amber-400">Attach the evidence that shows it was done first.</p>
      )}
      <Button size="sm" onClick={() => save.mutate()}
        disabled={save.isPending || needsProof || (status === "CANCELLED" && note.trim().length < 5)}>
        {save.isPending && <Loader2 className="animate-spin" />}
        Save progress
      </Button>
    </div>
  )
}

function EvidencePicker({ activity, onSaved }: { activity: ActivityDetail; onSaved: (a: ActivityDetail) => void }) {
  const [editing, setEditing] = useState(false)
  const [chosen, setChosen] = useState<string[]>([])
  const { data: docs = [] } = useQuery({
    queryKey: iqacKeys.evidence({ picker: true }),
    queryFn: () => iqacApi.evidence(),
    enabled: editing,
  })
  const save = useMutation({
    mutationFn: (ids: string[]) => iqacApi.setActivityEvidence(activity.id, ids),
    onSuccess: (a) => { toast.success("Evidence saved"); setEditing(false); onSaved(a) },
  })
  if (!editing) {
    return (
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={() => { setChosen(activity.evidence.map((d) => d.id)); setEditing(true) }}>
          <Paperclip /> Attach from the vault
        </Button>
        <EvidenceUploadDialog
          label="Upload new"
          variant="outline"
          criterionIds={activity.criteria.map((c) => c.id)}
          onUploaded={(doc) => save.mutate([...activity.evidence.map((d) => d.id), doc.id])}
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

interface Props {
  activityId: string | null
  planStatus: PlanStatus
  onClose: () => void
}

/** One activity: details, progress, proof and history. */
export function ActivitySheet({ activityId, planStatus, onClose }: Props) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const { data: activity } = useQuery({
    queryKey: iqacKeys.activity(activityId ?? ""),
    queryFn: () => iqacApi.activity(activityId!),
    enabled: !!activityId,
  })
  const refresh = (a?: ActivityDetail) => {
    if (a) qc.setQueryData(iqacKeys.activity(a.id), a)
    qc.invalidateQueries({ queryKey: iqacKeys.all })
  }
  const update = useMutation({
    mutationFn: (input: ActivityInput) => iqacApi.updateActivity(activityId!, input),
    onSuccess: (a) => { toast.success("Activity saved"); setEditing(false); refresh(a) },
  })
  const remove = useMutation({
    mutationFn: () => iqacApi.deleteActivity(activityId!),
    onSuccess: () => { toast.success("Activity removed"); refresh(); onClose() },
  })

  return (
    <Sheet open={!!activityId} onOpenChange={(v) => { if (!v) onClose() }}>
      <SheetContent className="w-full sm:max-w-lg overflow-y-auto">
        {!activity ? (
          <div className="m-4 h-40 animate-pulse rounded-lg bg-muted" />
        ) : (
          <>
            <SheetHeader>
              <SheetTitle className="pr-6 leading-snug">{activity.title}</SheetTitle>
              <SheetDescription>
                {activity.owner_name ?? "No owner yet"} · {activity.department_name ?? "Institution-wide"} · due{" "}
                {formatDate(activity.due_date)}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-5 px-4 pb-6">
              <div className="flex flex-wrap items-center gap-2">
                <ActivityStatusBadge status={activity.status} overdue={activity.overdue} />
                {activity.can_edit && (
                  <>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(true)}><Pencil /> Edit</Button>
                    {planStatus === "DRAFT" && (
                      <Button size="sm" variant="ghost" onClick={() => remove.mutate()} disabled={remove.isPending}>
                        <Trash2 /> Remove
                      </Button>
                    )}
                  </>
                )}
              </div>

              {activity.description && <p className="text-sm text-muted-foreground">{activity.description}</p>}
              {activity.progress_note && (
                <div className="rounded-lg bg-muted/50 p-3 text-sm">
                  <span className="font-medium">Latest note: </span>{activity.progress_note}
                </div>
              )}

              {activity.can_update ? (
                <ProgressForm key={`${activity.status}-${activity.updated_at}`} activity={activity} onSaved={refresh} />
              ) : planStatus === "DRAFT" ? (
                <p className="text-sm text-muted-foreground">Progress is reported once the IQAC Director approves the plan.</p>
              ) : null}

              <div className="space-y-2">
                <Label>Serves criteria</Label>
                {activity.criteria.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No criteria chosen.</p>
                ) : (
                  <ul className="space-y-1.5">
                    {activity.criteria.map((c) => (
                      <li key={c.id} className="flex gap-3 text-sm">
                        <span className="w-12 shrink-0 font-mono text-xs text-muted-foreground pt-0.5">{c.code}</span>
                        <span>{c.title}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-2">
                <Label>Evidence (proof of the work)</Label>
                {activity.evidence.length === 0 ? (
                  <p className="text-sm text-muted-foreground">Nothing attached yet.</p>
                ) : (
                  <ul className="divide-y rounded-lg border">
                    {activity.evidence.map((d) => (
                      <li key={d.id}>
                        <Link href={`/iqac/evidence/${d.id}`} className="flex items-center justify-between gap-3 p-2.5 text-sm hover:bg-muted/50">
                          <span className="truncate">{d.title}</span>
                          <EvidenceStatusBadge status={d.status} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
                {activity.can_update && <EvidencePicker activity={activity} onSaved={refresh} />}
              </div>

              <div className="space-y-2">
                <Label>History</Label>
                <ol className="space-y-2.5">
                  {activity.history.map((h, i) => {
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
              <ActivityFormDialog
                open={editing}
                onOpenChange={setEditing}
                activity={activity}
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
