"use client"

import { useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Check, Loader2, Plus, Trash2, X } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"

import { type GroupDetail, type Phase, type PhaseRule, type Policy, fydpApi } from "../../api"

export function MeetingsPanel({ group, policy }: { group: GroupDetail; policy: Policy }) {
  const queryClient = useQueryClient()
  const canAct = group.is_supervisor || group.can_manage
  const remove = useMutation({
    mutationFn: (id: string) => fydpApi.deleteMeeting(id),
    onSuccess: () => {
      toast.success("Meeting removed")
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
    },
  })

  return (
    <div className="space-y-4">
      {policy.rules.phases.map((phase) => {
        const meetings = group.meetings.filter((m) => m.phase === phase.code)
        const short = phase.min_meetings > 0 && meetings.length < phase.min_meetings
        return (
          <Card key={phase.code}>
            <CardHeader className="pb-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">
                  {phase.name}{" "}
                  <span className={cn("text-sm font-normal", short ? "text-amber-700 dark:text-amber-400" : "text-muted-foreground")}>
                    · {meetings.length}
                    {phase.min_meetings > 0 ? ` of ${phase.min_meetings}${phase.max_meetings && phase.max_meetings !== phase.min_meetings ? `–${phase.max_meetings}` : ""} follow-ups` : " reviews recorded"}
                  </span>
                </CardTitle>
                {canAct && <MeetingDialog group={group} phase={phase} />}
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {meetings.length === 0 && <p className="text-sm text-muted-foreground">None recorded.</p>}
              {meetings.map((m) => (
                <div key={m.id} className="rounded-md border p-3 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{new Date(m.met_on).toLocaleDateString()}</span>
                    {canAct && (
                      <Button size="icon" variant="ghost" aria-label="Remove meeting" disabled={remove.isPending} onClick={() => remove.mutate(m.id)}>
                        <Trash2 />
                      </Button>
                    )}
                  </div>
                  <ul className="mt-1 grid gap-x-4 gap-y-0.5 text-xs sm:grid-cols-2">
                    {m.checklist.map((c) => (
                      <li key={c.item} className={cn("flex items-center gap-1", !c.done && "text-muted-foreground")}>
                        {c.done ? <Check className="h-3 w-3 text-emerald-600" /> : <X className="h-3 w-3" />} {c.item}
                      </li>
                    ))}
                  </ul>
                  {m.notes && <p className="mt-2 whitespace-pre-line text-xs">{m.notes}</p>}
                </div>
              ))}
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}

function MeetingDialog({ group, phase }: { group: GroupDetail; phase: PhaseRule }) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [done, setDone] = useState<Record<string, boolean>>({})
  const [notes, setNotes] = useState("")
  const save = useMutation({
    mutationFn: () => fydpApi.addMeeting(group.id, {
      phase: phase.code as Phase,
      met_on: date,
      checklist: phase.monitoring_checklist.map((item) => ({ item, done: !!done[item] })),
      notes: notes.trim() || null,
    }),
    onSuccess: () => {
      toast.success("Follow-up recorded")
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
      setOpen(false)
      setDone({})
      setNotes("")
    },
  })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <Plus /> Record follow-up
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{phase.name} supervision follow-up</DialogTitle>
          <DialogDescription>Tick what this meeting verified.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2">
            <Label htmlFor="meeting-date">Date</Label>
            <Input id="meeting-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            {phase.monitoring_checklist.map((item) => (
              <label key={item} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-primary"
                  checked={!!done[item]}
                  onChange={(e) => setDone({ ...done, [item]: e.target.checked })}
                />
                {item}
              </label>
            ))}
          </div>
          <div className="space-y-2">
            <Label htmlFor="meeting-notes">Notes</Label>
            <Textarea id="meeting-notes" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </div>
        <DialogFooter showCloseButton>
          <Button disabled={!date || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="animate-spin" />} Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
