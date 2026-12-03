"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, CheckCircle2, Loader2, Settings2, ThumbsUp } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"

import {
  type Attempt, CHECKPOINT_LABEL, CHECKPOINTS, type Gate, type GroupDetail, OUTCOME_LABEL, type Policy,
  fydpApi,
} from "../../api"
import { TermSelect } from "../../pickers"

export function CheckpointCard({ group, attempt, gate, policy }: {
  group: GroupDetail
  attempt: Attempt
  gate: Gate
  policy: Policy
}) {
  const queryClient = useQueryClient()
  const rule = policy.rules.checkpoints.find((c) => c.code === attempt.checkpoint)!
  const { data: terms = [] } = useQuery({ queryKey: ["fydp", "lookup", "terms"], queryFn: fydpApi.terms })
  const { data: boards = [] } = useQuery({
    queryKey: ["fydp", "boards", "", attempt.checkpoint],
    queryFn: () => fydpApi.boards({ checkpoint: attempt.checkpoint }),
    enabled: rule.requires_board,
  })
  const board = boards.find((b) => b.id === attempt.board_id)
  const term = terms.find((t) => t.id === attempt.academic_term_id)

  const recommend = useMutation({
    mutationFn: () => fydpApi.recommend(attempt.id),
    onSuccess: () => {
      toast.success("Recommended to the board")
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
    },
  })

  const canRecommend = rule.requires_supervisor_recommendation && !attempt.supervisor_recommended_at &&
    (group.is_supervisor || group.can_manage)

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">
              {rule.name}{attempt.attempt_no > 1 ? ` · attempt ${attempt.attempt_no}` : ""}
            </CardTitle>
            <CardDescription>
              {[
                term ? `Term: ${term.name}` : "Term not set",
                rule.requires_board ? (board ? `Board: ${board.name}` : "No board assigned") : null,
                rule.marks_bearing ? (attempt.section_offering_id ? "Marks linked to a course offering" : "Marks not linked to an offering yet") : null,
                `If not passed: ${OUTCOME_LABEL[rule.on_fail].toLowerCase()}`,
              ].filter(Boolean).join(" · ")}
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            {canRecommend && (
              <Button size="sm" variant="outline" disabled={recommend.isPending} onClick={() => recommend.mutate()}>
                {recommend.isPending ? <Loader2 className="animate-spin" /> : <ThumbsUp />} Recommend to the board
              </Button>
            )}
            {group.can_manage && <AttemptSettings group={group} attempt={attempt} requiresBoard={rule.requires_board} marksBearing={rule.marks_bearing} />}
            {group.can_manage && (
              <>
                <DecisionDialog group={group} attempt={attempt} policy={policy} decision="APPROVE" disabled={!gate.passed} />
                <DecisionDialog group={group} attempt={attempt} policy={policy} decision="REJECT" />
              </>
            )}
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        {attempt.supervisor_recommended_at && (
          <p className="text-xs text-muted-foreground">
            Recommended by the supervisor on {new Date(attempt.supervisor_recommended_at).toLocaleDateString()}.
          </p>
        )}
        {gate.passed ? (
          <p className="flex items-center gap-2 text-emerald-700 dark:text-emerald-400">
            <CheckCircle2 className="h-4 w-4" /> Every condition of the guidebook is met. Ready for the board&apos;s decision.
          </p>
        ) : (
          <div>
            <p className="mb-1 flex items-center gap-2 font-medium text-amber-700 dark:text-amber-400">
              <AlertTriangle className="h-4 w-4" /> Before this checkpoint can be approved
            </p>
            <ul className="ml-6 list-disc space-y-0.5">
              {gate.blockers.map((b) => <li key={b}>{b}</li>)}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function AttemptSettings({ group, attempt, requiresBoard, marksBearing }: {
  group: GroupDetail
  attempt: Attempt
  requiresBoard: boolean
  marksBearing: boolean
}) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [termId, setTermId] = useState<string | null>(attempt.academic_term_id)
  const [boardId, setBoardId] = useState<string | null>(attempt.board_id)
  const [offeringId, setOfferingId] = useState<string | null>(attempt.section_offering_id)
  const { data: boards = [] } = useQuery({
    queryKey: ["fydp", "boards", "", attempt.checkpoint],
    queryFn: () => fydpApi.boards({ checkpoint: attempt.checkpoint }),
    enabled: open && requiresBoard,
  })
  const { data: offerings = [] } = useQuery({
    queryKey: ["fydp", "lookup", "offerings", termId ?? ""],
    queryFn: () => fydpApi.offerings(termId),
    enabled: open && marksBearing,
  })
  const save = useMutation({
    mutationFn: () => fydpApi.updateAttempt(attempt.id, {
      academic_term_id: termId,
      ...(requiresBoard ? { board_id: boardId } : {}),
      ...(marksBearing ? { section_offering_id: offeringId } : {}),
    }),
    onSuccess: () => {
      toast.success("Saved")
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
      void queryClient.invalidateQueries({ queryKey: ["fydp", "boards"] })
      setOpen(false)
    },
  })
  const boardChoices = boards.filter((b) => b.program_id === group.program_id)

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <Settings2 /> Settings
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{CHECKPOINT_LABEL[attempt.checkpoint]} settings</DialogTitle>
          <DialogDescription>Term, the board that examines the group, and where the phase marks are compiled.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2">
            <Label>Term</Label>
            <TermSelect value={termId} onChange={(v) => { setTermId(v); setOfferingId(null) }} />
          </div>
          {requiresBoard && (
            <div className="space-y-2">
              <Label>Board</Label>
              <Select value={boardId ?? ""} onValueChange={(v) => setBoardId((v as string) || null)}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={boardChoices.length ? "Select board" : "No board for this checkpoint yet"}>
                    {(v: string) => (v ? boards.find((b) => b.id === v)?.name : null) ?? (boardChoices.length ? "Select board" : "No board for this checkpoint yet")}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {boardChoices.map((b) => (
                    <SelectItem key={b.id} value={b.id}>{b.name} · {b.members.length} members</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          {marksBearing && (
            <div className="space-y-2">
              <Label>FYDP course offering for this phase&apos;s marks</Label>
              <Select value={offeringId ?? ""} onValueChange={(v) => setOfferingId((v as string) || null)}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={offerings.length ? "Select offering" : "No thesis/defense offering in this term"}>
                    {(v: string) => (v ? offerings.find((o) => o.id === v)?.label ?? "Linked offering" : offerings.length ? "Select offering" : "No thesis/defense offering in this term")}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {offerings.map((o) => <SelectItem key={o.id} value={o.id}>{o.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          )}
        </div>
        <DialogFooter showCloseButton>
          <Button disabled={save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="animate-spin" />} Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function DecisionDialog({ group, attempt, policy, decision, disabled }: {
  group: GroupDetail
  attempt: Attempt
  policy: Policy
  decision: "APPROVE" | "REJECT"
  disabled?: boolean
}) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState("")
  const [termId, setTermId] = useState<string | null>(null)
  const rule = policy.rules.checkpoints.find((c) => c.code === attempt.checkpoint)!
  const nextIndex = CHECKPOINTS.indexOf(attempt.checkpoint) + 1
  const next = CHECKPOINTS[nextIndex] as (typeof CHECKPOINTS)[number] | undefined
  const nextRule = next ? policy.rules.checkpoints.find((c) => c.code === next) : undefined
  const asksForTerm = decision === "APPROVE"
    ? !!nextRule && nextRule.phase !== rule.phase
    : rule.on_fail === "NEXT_TERM"

  const decide = useMutation({
    mutationFn: () => fydpApi.decide(attempt.id, {
      decision,
      note: note.trim() || null,
      next_academic_term_id: termId,
    }),
    onSuccess: (res) => {
      toast.success(
        decision === "APPROVE"
          ? res.stage === "COMPLETED" ? "FYDP completed" : `Moved to ${CHECKPOINT_LABEL[res.stage as keyof typeof CHECKPOINT_LABEL]}`
          : `Recorded: ${OUTCOME_LABEL[res.attempt.outcome].toLowerCase()}`,
      )
      void queryClient.invalidateQueries({ queryKey: ["fydp"] })
      setOpen(false)
    },
  })

  const title = decision === "APPROVE"
    ? `Approve ${rule.name}`
    : `Not passed: ${OUTCOME_LABEL[rule.on_fail].toLowerCase()}`

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant={decision === "APPROVE" ? "default" : "outline"} disabled={disabled} />}>
        {decision === "APPROVE" ? "Approve" : OUTCOME_LABEL[rule.on_fail]}
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {decision === "APPROVE"
              ? next
                ? `${group.code} moves on to ${CHECKPOINT_LABEL[next]}.`
                : `${group.code} completes the FYDP.`
              : `A new ${rule.name.toLowerCase()} attempt opens for ${group.code}. Marks already given stay on record and are locked.`}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          {asksForTerm && (
            <div className="space-y-2">
              <Label>{decision === "APPROVE" ? `Term for ${next ? CHECKPOINT_LABEL[next] : "the next phase"}` : "Term of the next attempt"}</Label>
              <TermSelect value={termId} onChange={setTermId} />
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="decision-note">Board&apos;s note <span className="text-muted-foreground">(shown to the group)</span></Label>
            <Textarea id="decision-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
        </div>
        <DialogFooter showCloseButton>
          <Button
            variant={decision === "APPROVE" ? "default" : "destructive"}
            disabled={decide.isPending}
            onClick={() => decide.mutate()}
          >
            {decide.isPending && <Loader2 className="animate-spin" />} Record decision
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
