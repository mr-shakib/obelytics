"use client"

import Link from "next/link"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, ArrowLeft, FileCheck2, Loader2, Lock, Pencil, Plus } from "lucide-react"
import { toast } from "sonner"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { MultiCombobox } from "@/components/ui/multi-combobox"
import { Textarea } from "@/components/ui/textarea"
import { CqiStatusBadge, formatDate } from "@/components/iqac/badges"
import { CqiItemFormDialog } from "@/components/iqac/cqi-item-form"
import { CqiItemSheet } from "@/components/iqac/cqi-item-sheet"
import { criterionOptions, iqacKeys, useAllFrameworkDetails, useIqacMe } from "@/components/iqac/use-iqac"
import { MEETING_TYPE_LABELS, iqacApi, type CqiItemInput, type MeetingDetail, type MeetingInput } from "@/lib/api/iqac"
import { MeetingFormDialog } from "../meeting-form"

function FinalizeDialog({ meeting, canUpload, onDone }: {
  meeting: MeetingDetail
  canUpload: boolean
  onDone: (m: MeetingDetail) => void
}) {
  const [open, setOpen] = useState(false)
  const [file, setFile] = useState(canUpload)
  const { frameworks } = useAllFrameworkDetails()
  const iqacCriterion = frameworks.find((f) => f.code === "BAC")
    ?.standard_list.flatMap((s) => s.criteria).find((c) => c.code === "10-1")
  const [chosen, setChosen] = useState<string[] | null>(null)
  const criteria = chosen ?? (iqacCriterion ? [iqacCriterion.id] : [])
  const finalize = useMutation({
    mutationFn: () => iqacApi.finalizeMeeting(meeting.id, file, file ? criteria : []),
    onSuccess: (m) => {
      toast.success(m.minutes_document_id ? "Minutes final and filed in the evidence vault" : "Minutes final")
      setOpen(false)
      onDone(m)
    },
  })
  const now = new Date()
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`
  const future = meeting.held_on > today
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" disabled={!meeting.minutes?.trim()} />}>
        <Lock /> Finalize minutes
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Finalize the minutes</DialogTitle>
          <DialogDescription>
            The minutes, attendance and decisions can&apos;t be changed afterwards. Decisions stay on the CQI register and are followed up there.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          {future && (
            <p className="text-sm text-amber-700 dark:text-amber-400">This meeting is dated in the future; it can be finalized once it has been held.</p>
          )}
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-primary" checked={file} disabled={!canUpload}
              onChange={(e) => setFile(e.target.checked)} />
            <span>
              File the minutes in the evidence vault as a PDF
              <span className="block text-xs text-muted-foreground">An IQAC reviewer verifies it like any other document.</span>
            </span>
          </label>
          {file && (
            <div className="space-y-1.5">
              <Label>Criteria the minutes support</Label>
              <MultiCombobox
                options={criterionOptions(frameworks)}
                values={criteria}
                onValuesChange={setChosen}
                placeholder="Choose criteria"
                searchPlaceholder="Search criteria"
                triggerClassName="w-full"
              />
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={() => finalize.mutate()} disabled={finalize.isPending || future}>
            {finalize.isPending && <Loader2 className="animate-spin" />}
            Finalize
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function MinutesEditor({ meeting, onSaved }: { meeting: MeetingDetail; onSaved: (m: MeetingDetail) => void }) {
  const [text, setText] = useState(meeting.minutes ?? "")
  const save = useMutation({
    mutationFn: () => iqacApi.updateMeeting(meeting.id, { minutes: text }),
    onSuccess: (m) => { toast.success("Minutes saved"); onSaved(m) },
  })
  const dirty = text !== (meeting.minutes ?? "")
  return (
    <div className="space-y-2">
      <Textarea rows={12} value={text} onChange={(e) => setText(e.target.value)}
        placeholder={"What was discussed under each agenda item, and what was resolved.\n\nRecord each decision that needs action below, so it is followed up on the CQI register."} />
      <div className="flex items-center gap-3">
        <Button size="sm" variant={dirty ? "default" : "outline"} onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
          {save.isPending && <Loader2 className="animate-spin" />}
          Save minutes
        </Button>
        {dirty && <span className="text-xs text-muted-foreground">Unsaved changes</span>}
      </div>
    </div>
  )
}

/** One meeting: agenda, attendance, minutes and the decisions it put on the register. */
export function MeetingDetailClient({ id }: { id: string }) {
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const [editing, setEditing] = useState(false)
  const [deciding, setDeciding] = useState(false)
  const [openItem, setOpenItem] = useState<string | null>(null)
  const { data: meeting, isLoading, error } = useQuery({ queryKey: iqacKeys.meeting(id), queryFn: () => iqacApi.meeting(id) })

  const refresh = (m?: MeetingDetail) => {
    if (m) qc.setQueryData(iqacKeys.meeting(m.id), m)
    qc.invalidateQueries({ queryKey: iqacKeys.all })
  }
  const update = useMutation({
    mutationFn: (input: MeetingInput) => iqacApi.updateMeeting(id, input),
    onSuccess: (m) => { toast.success("Meeting saved"); setEditing(false); refresh(m) },
  })
  const decide = useMutation({
    mutationFn: (input: CqiItemInput) => iqacApi.addDecision(id, input),
    onSuccess: (m) => { toast.success("Decision added to the CQI register"); setDeciding(false); refresh(m) },
  })

  if (isLoading) return <div className="h-64 animate-pulse rounded-lg bg-muted" />
  if (error || !meeting) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>Couldn&apos;t load the meeting</AlertTitle>
        <AlertDescription>{(error as Error | null)?.message ?? "Not found"}</AlertDescription>
      </Alert>
    )
  }

  return (
    <div className="space-y-6">
      <Link href="/iqac/meetings" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" /> Meetings
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">{meeting.title}</h1>
            {meeting.status === "FINALIZED" ? (
              <Badge variant="outline" className="gap-1 font-normal"><FileCheck2 className="h-3 w-3" /> Minutes final</Badge>
            ) : (
              <Badge variant="outline" className="font-normal border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-300">Minutes open</Badge>
            )}
          </div>
          <p className="text-sm text-muted-foreground">
            {MEETING_TYPE_LABELS[meeting.meeting_type]} · {formatDate(meeting.held_on)}
            {meeting.location ? ` · ${meeting.location}` : ""}
          </p>
          {meeting.finalized_at && (
            <p className="text-sm text-muted-foreground">
              Finalized by {meeting.finalized_by_name ?? "the IQAC"} on {formatDate(meeting.finalized_at)}
              {meeting.minutes_document_id && (
                <> · <Link href={`/iqac/evidence/${meeting.minutes_document_id}`} className="text-foreground underline-offset-4 hover:underline">filed in the evidence vault</Link></>
              )}
            </p>
          )}
        </div>
        {meeting.can_manage && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => setEditing(true)}><Pencil /> Edit details</Button>
            <FinalizeDialog meeting={meeting} canUpload={!!me?.can_upload} onDone={refresh} />
          </div>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="space-y-6">
          <Card>
            <CardHeader><CardTitle className="text-base">Agenda</CardTitle></CardHeader>
            <CardContent>
              {meeting.agenda
                ? <p className="whitespace-pre-line text-sm">{meeting.agenda}</p>
                : <p className="text-sm text-muted-foreground">No agenda recorded.</p>}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle className="text-base">Minutes</CardTitle></CardHeader>
            <CardContent>
              {meeting.can_manage ? (
                <MinutesEditor key={meeting.minutes ?? ""} meeting={meeting} onSaved={refresh} />
              ) : meeting.minutes ? (
                <p className="whitespace-pre-line text-sm">{meeting.minutes}</p>
              ) : (
                <p className="text-sm text-muted-foreground">Not written yet.</p>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2 space-y-0">
              <CardTitle className="text-base">Decisions and actions</CardTitle>
              {meeting.can_manage && (
                <Button size="sm" variant="outline" onClick={() => setDeciding(true)}><Plus /> Add decision</Button>
              )}
            </CardHeader>
            <CardContent>
              {meeting.decision_items.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No decisions recorded.{meeting.can_manage ? " Each one that needs action goes on the CQI register with an owner." : ""}
                </p>
              ) : (
                <ul className="divide-y rounded-lg border">
                  {meeting.decision_items.map((i) => (
                    <li key={i.id}>
                      <button type="button" onClick={() => setOpenItem(i.id)}
                        className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 p-3 text-left text-sm hover:bg-muted/50">
                        <span className="w-16 font-mono text-xs text-muted-foreground">{i.ref}</span>
                        <span className="min-w-0 flex-1">
                          <span className="font-medium">{i.title}</span>
                          <span className="block text-xs text-muted-foreground">
                            {i.owner_name ?? "No owner yet"}{i.due_date ? ` · due ${formatDate(i.due_date)}` : ""}
                          </span>
                        </span>
                        <CqiStatusBadge status={i.status} overdue={i.overdue} cycle={i.cycle} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>

        <Card className="h-fit">
          <CardHeader><CardTitle className="text-base">Present</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-sm">
            {meeting.attendee_list.length === 0 ? (
              <p className="text-muted-foreground">No attendees recorded.</p>
            ) : (
              <ul className="space-y-1">
                {meeting.attendee_list.map((a) => <li key={a.id}>{a.name}</li>)}
              </ul>
            )}
            {meeting.guests && (
              <div>
                <p className="text-xs font-medium text-muted-foreground">Also present</p>
                <p>{meeting.guests}</p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {editing && (
        <MeetingFormDialog open={editing} onOpenChange={setEditing} meeting={meeting} saving={update.isPending}
          onSave={(input) => update.mutate(input)} />
      )}
      {deciding && (
        <CqiItemFormDialog open={deciding} onOpenChange={setDeciding} decision saving={decide.isPending}
          onSave={(input) => decide.mutate(input)} />
      )}
      <CqiItemSheet itemId={openItem} onClose={() => setOpenItem(null)} />
    </div>
  )
}
