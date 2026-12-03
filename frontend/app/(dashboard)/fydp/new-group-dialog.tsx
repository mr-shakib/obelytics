"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Loader2, Plus, X } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { useAppStore } from "@/lib/stores/app-store"

import { fydpApi, type PersonRef, type StudentRef } from "./api"
import { StaffSearch, StudentSearch, TermSelect } from "./pickers"

export function NewGroupDialog() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const activeProgramId = useAppStore((s) => s.activeProgramId)
  const [open, setOpen] = useState(false)
  const [programId, setProgramId] = useState<string | null>(null)
  const [title, setTitle] = useState("")
  const [problem, setProblem] = useState("")
  const [supervisor, setSupervisor] = useState<PersonRef | null>(null)
  const [coSupervisor, setCoSupervisor] = useState<PersonRef | null>(null)
  const [termId, setTermId] = useState<string | null>(null)
  const [students, setStudents] = useState<StudentRef[]>([])

  const { data: programs = [] } = useQuery({
    queryKey: ["fydp", "lookup", "programs"],
    queryFn: fydpApi.programs,
    enabled: open,
  })
  const program = programId ?? activeProgramId ?? (programs.length === 1 ? programs[0].id : null)

  const create = useMutation({
    mutationFn: () =>
      fydpApi.createGroup({
        program_id: program as string,
        title: title.trim(),
        problem_statement: problem.trim() || null,
        supervisor_user_id: supervisor?.id ?? null,
        co_supervisor_user_id: coSupervisor?.id ?? null,
        academic_term_id: termId,
        student_ids: students.map((s) => s.id),
      }),
    onSuccess: (group) => {
      toast.success(`${group.code} created`)
      void queryClient.invalidateQueries({ queryKey: ["fydp", "groups"] })
      setOpen(false)
      router.push(`/fydp/groups/${group.id}`)
    },
  })

  const ready = !!program && title.trim().length >= 3

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" />}>
        <Plus /> New group
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>New FYDP group</DialogTitle>
          <DialogDescription>
            The group starts at the proposal stage. Students and supervisors can be changed later.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          {!activeProgramId && programs.length > 1 && (
            <div className="space-y-2">
              <Label>Program</Label>
              <Select value={program ?? ""} onValueChange={(v) => setProgramId((v as string) || null)}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder="Select program">
                    {(v: string) => (v ? programs.find((p) => p.id === v)?.title : null) ?? "Select program"}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {programs.map((p) => (
                    <SelectItem key={p.id} value={p.id}>{p.title} ({p.acronym})</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="fydp-title">Project title</Label>
            <Input id="fydp-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="fydp-problem">Problem statement <span className="text-muted-foreground">(optional)</span></Label>
            <Textarea id="fydp-problem" rows={3} value={problem} onChange={(e) => setProblem(e.target.value)} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <PersonField label="Supervisor" person={supervisor} onChange={setSupervisor} exclude={coSupervisor ? [coSupervisor.id] : []} />
            <PersonField label="Co-supervisor (optional)" person={coSupervisor} onChange={setCoSupervisor} exclude={supervisor ? [supervisor.id] : []} />
          </div>
          <div className="space-y-2">
            <Label>Title Defense term <span className="text-muted-foreground">(optional)</span></Label>
            <TermSelect value={termId} onChange={setTermId} />
          </div>
          <div className="space-y-2">
            <Label>Students</Label>
            {students.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {students.map((s) => (
                  <span key={s.id} className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs">
                    {s.student_id_number} · {s.full_name}
                    <button type="button" aria-label="Remove" onClick={() => setStudents(students.filter((x) => x.id !== s.id))}>
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            )}
            <StudentSearch
              programId={program}
              exclude={students.map((s) => s.id)}
              onPick={(s) => setStudents([...students, s])}
            />
          </div>
        </div>
        <DialogFooter showCloseButton>
          <Button disabled={!ready || create.isPending} onClick={() => create.mutate()}>
            {create.isPending && <Loader2 className="animate-spin" />} Create group
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function PersonField({
  label,
  person,
  onChange,
  exclude,
}: {
  label: string
  person: PersonRef | null
  onChange: (p: PersonRef | null) => void
  exclude: string[]
}) {
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      {person ? (
        <div className="flex items-center justify-between rounded-md border px-3 py-1.5 text-sm">
          <span className="truncate">{person.full_name ?? person.email}</span>
          <button type="button" aria-label="Clear" onClick={() => onChange(null)}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : (
        <StaffSearch onPick={onChange} exclude={exclude} placeholder="Search staff" />
      )}
    </div>
  )
}
