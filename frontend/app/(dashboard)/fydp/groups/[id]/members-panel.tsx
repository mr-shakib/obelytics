"use client"

import { useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Loader2, Pencil, Plus, Trash2, UserMinus } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"

import { type GroupDetail, type PersonRef, type ResearchOutput, fydpApi } from "../../api"
import { StaffSearch, StudentSearch } from "../../pickers"

export function MembersPanel({ group }: { group: GroupDetail }) {
  const queryClient = useQueryClient()
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
  const add = useMutation({
    mutationFn: (studentId: string) => fydpApi.addMember(group.id, studentId),
    onSuccess: () => { toast.success("Member added"); void refresh() },
  })
  const withdraw = useMutation({
    mutationFn: (studentId: string) => fydpApi.withdrawMember(group.id, studentId),
    onSuccess: () => { toast.success("Member withdrawn"); void refresh() },
  })

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">Students</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {group.members.map((m) => (
            <div key={m.student_id} className="flex items-center justify-between gap-2 text-sm">
              <span>
                {m.student_id_number} · {m.full_name}
                {m.status === "WITHDRAWN" && <Badge variant="outline" className="ml-2">Withdrawn</Badge>}
              </span>
              {group.can_manage && m.status === "ACTIVE" && (
                <Button size="icon" variant="ghost" aria-label="Withdraw" disabled={withdraw.isPending}
                  onClick={() => withdraw.mutate(m.student_id)}>
                  <UserMinus />
                </Button>
              )}
            </div>
          ))}
          {group.can_manage && (
            <StudentSearch
              programId={group.program_id}
              exclude={group.members.filter((m) => m.status === "ACTIVE").map((m) => m.student_id)}
              onPick={(s) => add.mutate(s.id)}
            />
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="text-base">Project and supervision</CardTitle>
            {group.can_manage && <EditGroupDialog group={group} />}
          </div>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p><span className="text-muted-foreground">Supervisor:</span> {group.supervisor?.full_name ?? "Not assigned"}</p>
          <p><span className="text-muted-foreground">Co-supervisor:</span> {group.co_supervisor?.full_name ?? "None"}</p>
        </CardContent>
      </Card>
    </div>
  )
}

function EditGroupDialog({ group }: { group: GroupDetail }) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState(group.title)
  const [problem, setProblem] = useState(group.problem_statement ?? "")
  const [supervisor, setSupervisor] = useState<PersonRef | null>(group.supervisor)
  const [coSupervisor, setCoSupervisor] = useState<PersonRef | null>(group.co_supervisor)
  const save = useMutation({
    mutationFn: () => fydpApi.updateGroup(group.id, {
      title: title.trim(),
      problem_statement: problem.trim() || null,
      supervisor_user_id: supervisor?.id ?? null,
      co_supervisor_user_id: coSupervisor?.id ?? null,
    }),
    onSuccess: () => {
      toast.success("Saved")
      void queryClient.invalidateQueries({ queryKey: ["fydp"] })
      setOpen(false)
    },
  })
  const person = (label: string, p: PersonRef | null, set: (p: PersonRef | null) => void) => (
    <div className="space-y-2">
      <Label>{label}</Label>
      {p ? (
        <div className="flex items-center justify-between rounded-md border px-3 py-1.5 text-sm">
          <span className="truncate">{p.full_name ?? p.email}</span>
          <Button size="sm" variant="ghost" onClick={() => set(null)}>Change</Button>
        </div>
      ) : (
        <StaffSearch onPick={set} placeholder="Search staff" />
      )}
    </div>
  )
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <Pencil /> Edit
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader><DialogTitle>Edit {group.code}</DialogTitle></DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2">
            <Label htmlFor="g-title">Title</Label>
            <Input id="g-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="g-problem">Problem statement</Label>
            <Textarea id="g-problem" rows={3} value={problem} onChange={(e) => setProblem(e.target.value)} />
          </div>
          {person("Supervisor", supervisor, setSupervisor)}
          {person("Co-supervisor", coSupervisor, setCoSupervisor)}
        </div>
        <DialogFooter showCloseButton>
          <Button disabled={title.trim().length < 3 || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="animate-spin" />} Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

const KINDS: ResearchOutput["kind"][] = ["JOURNAL", "CONFERENCE", "OTHER"]
const STATUSES: ResearchOutput["status"][] = ["PLANNED", "SUBMITTED", "ACCEPTED", "PUBLISHED", "REJECTED"]
const title = (s: string) => s.charAt(0) + s.slice(1).toLowerCase()

/** §9 of the guidebook: publication is encouraged, not required. */
export function ResearchPanel({ group }: { group: GroupDetail }) {
  const queryClient = useQueryClient()
  const canAct = group.is_supervisor || group.can_manage
  const [kind, setKind] = useState<ResearchOutput["kind"]>("CONFERENCE")
  const [status, setStatus] = useState<ResearchOutput["status"]>("PLANNED")
  const [name, setName] = useState("")
  const [venue, setVenue] = useState("")
  const [url, setUrl] = useState("")
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
  const add = useMutation({
    mutationFn: () => fydpApi.addResearchOutput(group.id, {
      kind, status, title: name.trim(), venue: venue.trim() || null, url: url.trim() || null, year: null,
    }),
    onSuccess: () => { toast.success("Added"); setName(""); setVenue(""); setUrl(""); void refresh() },
  })
  const remove = useMutation({
    mutationFn: (id: string) => fydpApi.deleteResearchOutput(id),
    onSuccess: () => void refresh(),
  })
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">Research outputs</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="text-muted-foreground">Publication is not mandatory; the guidebook encourages journal papers, conference participation and research extensions.</p>
        {group.research_outputs.map((r) => (
          <div key={r.id} className="flex items-start justify-between gap-2 rounded-md border p-2">
            <div className="min-w-0">
              <div className="font-medium">{r.url ? <a href={r.url} target="_blank" rel="noreferrer" className="hover:underline">{r.title}</a> : r.title}</div>
              <div className="text-xs text-muted-foreground">{[title(r.kind), r.venue, title(r.status)].filter(Boolean).join(" · ")}</div>
            </div>
            {canAct && (
              <Button size="icon" variant="ghost" aria-label="Remove" onClick={() => remove.mutate(r.id)}>
                <Trash2 />
              </Button>
            )}
          </div>
        ))}
        {canAct && (
          <div className="grid gap-2 sm:grid-cols-2">
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Paper title" className="sm:col-span-2" />
            <Input value={venue} onChange={(e) => setVenue(e.target.value)} placeholder="Journal or conference" />
            <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Link (optional)" />
            <Select value={kind} onValueChange={(v) => setKind(v as ResearchOutput["kind"])}>
              <SelectTrigger className="w-full"><SelectValue>{(v: string) => title(v)}</SelectValue></SelectTrigger>
              <SelectContent>{KINDS.map((k) => <SelectItem key={k} value={k}>{title(k)}</SelectItem>)}</SelectContent>
            </Select>
            <Select value={status} onValueChange={(v) => setStatus(v as ResearchOutput["status"])}>
              <SelectTrigger className="w-full"><SelectValue>{(v: string) => title(v)}</SelectValue></SelectTrigger>
              <SelectContent>{STATUSES.map((s) => <SelectItem key={s} value={s}>{title(s)}</SelectItem>)}</SelectContent>
            </Select>
            <Button size="sm" className="sm:col-span-2 sm:w-fit" disabled={name.trim().length < 3 || add.isPending} onClick={() => add.mutate()}>
              {add.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Add research output
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
