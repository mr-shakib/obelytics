"use client"

import { useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Loader2, Plus, Users, X } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { useAppStore } from "@/lib/stores/app-store"

import {
  BOARD_CHECKPOINTS, BOARD_ROLE_LABEL, CHECKPOINT_LABEL, OUTCOME_LABEL,
  type Board, type BoardCheckpoint, type BoardRole, fydpApi, outcomeVariant,
} from "./api"
import { StaffSearch, TermSelect } from "./pickers"

type MemberDraft = { user_id: string; name: string; member_role: BoardRole }

export function BoardsPanel({ canManage }: { canManage: boolean }) {
  const activeProgramId = useAppStore((s) => s.activeProgramId)
  const [checkpoint, setCheckpoint] = useState<BoardCheckpoint | "ALL">("ALL")
  const { data: boards = [], isLoading } = useQuery({
    queryKey: ["fydp", "boards", activeProgramId ?? "", checkpoint],
    queryFn: () => fydpApi.boards({
      program_id: activeProgramId,
      checkpoint: checkpoint === "ALL" ? null : checkpoint,
    }),
  })
  const { data: terms = [] } = useQuery({ queryKey: ["fydp", "lookup", "terms"], queryFn: fydpApi.terms })
  const termName = (id: string | null) => (id ? terms.find((t) => t.id === id)?.name : null)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Select value={checkpoint} onValueChange={(v) => setCheckpoint(v as BoardCheckpoint | "ALL")}>
          <SelectTrigger className="w-56">
            <SelectValue>{(v: string) => (v === "ALL" ? "All boards" : CHECKPOINT_LABEL[v as BoardCheckpoint])}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All boards</SelectItem>
            {BOARD_CHECKPOINTS.map((c) => <SelectItem key={c} value={c}>{CHECKPOINT_LABEL[c]}</SelectItem>)}
          </SelectContent>
        </Select>
        <div className="flex-1" />
        {canManage && <BoardDialog />}
      </div>

      {isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : boards.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {canManage ? "No boards yet. A board examines groups at one checkpoint." : "You don't sit on any FYDP board."}
        </p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {boards.map((b) => (
            <Card key={b.id}>
              <CardHeader className="pb-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <CardTitle className="text-base">{b.name}</CardTitle>
                    <p className="text-xs text-muted-foreground">
                      {[
                        CHECKPOINT_LABEL[b.checkpoint],
                        termName(b.academic_term_id),
                        b.scheduled_at ? new Date(b.scheduled_at).toLocaleString() : null,
                        b.venue,
                      ].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                  {canManage && <BoardDialog board={b} />}
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <div className="space-y-1">
                  {b.members.length === 0 && <p className="text-xs text-muted-foreground">No members yet.</p>}
                  {b.members.map((m) => (
                    <div key={m.user_id} className="flex items-center justify-between gap-2">
                      <span className="truncate">{m.full_name ?? m.email}</span>
                      <Badge variant={m.member_role === "EXTERNAL_EXAMINER" ? "default" : "outline"}>
                        {BOARD_ROLE_LABEL[m.member_role]}
                      </Badge>
                    </div>
                  ))}
                  {b.checkpoint === "FINAL_DEFENSE" && !b.members.some((m) => m.member_role === "EXTERNAL_EXAMINER") && (
                    <p className="text-xs text-amber-700 dark:text-amber-400">A Final Defense board needs an external examiner.</p>
                  )}
                </div>
                {b.attempts.length > 0 && (
                  <div className="border-t pt-2">
                    <p className="mb-1 text-xs font-medium text-muted-foreground">Groups</p>
                    <div className="space-y-1">
                      {b.attempts.map((a) => (
                        <div key={a.attempt_id} className="flex items-center justify-between gap-2">
                          <Link href={`/fydp/groups/${a.group_id}`} className="truncate hover:underline">
                            {a.group_code} <span className="text-muted-foreground">· {a.group_title}</span>
                          </Link>
                          <Badge variant={outcomeVariant(a.outcome)}>
                            {OUTCOME_LABEL[a.outcome]}{a.attempt_no > 1 ? ` (try ${a.attempt_no})` : ""}
                          </Badge>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}

/** Create a board, or edit the members of an existing one. */
function BoardDialog({ board }: { board?: Board }) {
  const queryClient = useQueryClient()
  const activeProgramId = useAppStore((s) => s.activeProgramId)
  const [open, setOpen] = useState(false)
  const [checkpoint, setCheckpoint] = useState<BoardCheckpoint>("TITLE_DEFENSE")
  const [name, setName] = useState("")
  const [termId, setTermId] = useState<string | null>(null)
  const [scheduledAt, setScheduledAt] = useState("")
  const [venue, setVenue] = useState("")
  const [programId, setProgramId] = useState<string | null>(null)
  const [members, setMembers] = useState<MemberDraft[]>(
    board?.members.map((m) => ({ user_id: m.user_id, name: m.full_name ?? m.email ?? "", member_role: m.member_role })) ?? [],
  )
  const { data: programs = [] } = useQuery({
    queryKey: ["fydp", "lookup", "programs"],
    queryFn: fydpApi.programs,
    enabled: open && !board,
  })
  const program = programId ?? activeProgramId ?? (programs.length === 1 ? programs[0].id : null)

  const save = useMutation({
    mutationFn: () => {
      const payload = members.map(({ user_id, member_role }) => ({ user_id, member_role }))
      return board
        ? fydpApi.setBoardMembers(board.id, payload)
        : fydpApi.createBoard({
            program_id: program as string,
            checkpoint,
            name: name.trim(),
            academic_term_id: termId,
            scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
            venue: venue.trim() || null,
            members: payload,
          })
    },
    onSuccess: () => {
      toast.success(board ? "Board members saved" : "Board created")
      void queryClient.invalidateQueries({ queryKey: ["fydp", "boards"] })
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group"] })
      setOpen(false)
    },
  })

  const ready = board ? true : !!program && name.trim().length >= 2

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant={board ? "outline" : "default"} />}>
        {board ? <><Users /> Members</> : <><Plus /> New board</>}
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{board ? `Members of ${board.name}` : "New evaluation board"}</DialogTitle>
          <DialogDescription>
            Title Defense and Phase-I boards are internal. The Final Defense board must include an external examiner,
            who gives the Phase-II examiner marks.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          {!board && (
            <>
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
                      {programs.map((p) => <SelectItem key={p.id} value={p.id}>{p.title}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
              )}
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label>Checkpoint</Label>
                  <Select value={checkpoint} onValueChange={(v) => setCheckpoint(v as BoardCheckpoint)}>
                    <SelectTrigger className="w-full">
                      <SelectValue>{(v: string) => CHECKPOINT_LABEL[v as BoardCheckpoint]}</SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      {BOARD_CHECKPOINTS.map((c) => <SelectItem key={c} value={c}>{CHECKPOINT_LABEL[c]}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="board-name">Name</Label>
                  <Input id="board-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Board A" />
                </div>
                <div className="space-y-2">
                  <Label>Term</Label>
                  <TermSelect value={termId} onChange={setTermId} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="board-when">Scheduled</Label>
                  <Input id="board-when" type="datetime-local" value={scheduledAt} onChange={(e) => setScheduledAt(e.target.value)} />
                </div>
              </div>
              <div className="space-y-2">
                <Label htmlFor="board-venue">Venue</Label>
                <Input id="board-venue" value={venue} onChange={(e) => setVenue(e.target.value)} />
              </div>
            </>
          )}
          <div className="space-y-2">
            <Label>Members</Label>
            {members.map((m, i) => (
              <div key={m.user_id} className="flex items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-sm">{m.name}</span>
                <Select
                  value={m.member_role}
                  onValueChange={(v) => setMembers(members.map((x, j) => (j === i ? { ...x, member_role: v as BoardRole } : x)))}
                >
                  <SelectTrigger className="w-44">
                    <SelectValue>{(v: string) => BOARD_ROLE_LABEL[v as BoardRole]}</SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {(Object.keys(BOARD_ROLE_LABEL) as BoardRole[]).map((r) => (
                      <SelectItem key={r} value={r}>{BOARD_ROLE_LABEL[r]}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button size="icon" variant="ghost" aria-label="Remove" onClick={() => setMembers(members.filter((_, j) => j !== i))}>
                  <X />
                </Button>
              </div>
            ))}
            <StaffSearch
              exclude={members.map((m) => m.user_id)}
              onPick={(p) => setMembers([...members, { user_id: p.id, name: p.full_name ?? p.email ?? "", member_role: "INTERNAL_EVALUATOR" }])}
              placeholder="Add a member: search staff"
            />
            <p className="text-xs text-muted-foreground">
              An external examiner needs a staff account with the External Examiner role.
            </p>
          </div>
        </div>
        <DialogFooter showCloseButton>
          <Button disabled={!ready || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="animate-spin" />} {board ? "Save members" : "Create board"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
