"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Copy, Loader2, Lock, Save } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { cn } from "@/lib/utils"

import { type EvaluatorRole, type GroupDetail, type MarksGrid, OUTCOME_LABEL, PHASE_LABEL, type Policy, fydpApi } from "../../api"

const key = (studentId: string, role: EvaluatorRole, co: string) => `${studentId}|${role}:${co}`

export function MarksPanel({ group, policy }: { group: GroupDetail; policy: Policy }) {
  const examined = group.attempts.filter(
    (a) => policy.rules.checkpoints.find((c) => c.code === a.checkpoint)?.marks_bearing,
  )
  const preferred = examined.find((a) => a.id === group.current_attempt_id) ?? examined.at(-1)
  const [chosen, setChosen] = useState<string | null>(null)
  const attemptId = chosen ?? preferred?.id ?? null

  if (examined.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Marks are given at the Title Defense, Phase-I and Final Defense boards. This group has not reached one yet.
      </p>
    )
  }

  const label = (id: string) => {
    const a = examined.find((x) => x.id === id)!
    const phase = policy.rules.checkpoints.find((c) => c.code === a.checkpoint)!.phase
    return `${PHASE_LABEL[phase]}${a.attempt_no > 1 ? ` · attempt ${a.attempt_no}` : ""} · ${OUTCOME_LABEL[a.outcome]}`
  }

  return (
    <div className="space-y-4">
      {examined.length > 1 && (
        <Select value={attemptId ?? ""} onValueChange={(v) => setChosen(v as string)}>
          <SelectTrigger className="w-72">
            <SelectValue>{(v: string) => (v ? label(v) : null)}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {examined.map((a) => <SelectItem key={a.id} value={a.id}>{label(a.id)}</SelectItem>)}
          </SelectContent>
        </Select>
      )}
      {attemptId && <MarksGridEditor key={attemptId} groupId={group.id} attemptId={attemptId} />}
    </div>
  )
}

function MarksGridEditor({ groupId, attemptId }: { groupId: string; attemptId: string }) {
  const { data: grid, isLoading, dataUpdatedAt } = useQuery({
    queryKey: ["fydp", "marks", attemptId],
    queryFn: () => fydpApi.marks(attemptId),
  })
  if (isLoading || !grid) return <Skeleton className="h-40 w-full" />
  // Remount on fresh data so the draft starts from what is saved.
  return <MarksTable key={dataUpdatedAt} grid={grid} groupId={groupId} attemptId={attemptId} />
}

function initialDraft(grid: MarksGrid): Record<string, string> {
  const draft: Record<string, string> = {}
  for (const row of grid.rows) {
    for (const col of grid.columns) {
      const v = row.marks[`${col.evaluator_role}:${col.co_code}`]
      draft[key(row.student_id, col.evaluator_role, col.co_code)] = v === undefined ? "" : String(Number(v))
    }
  }
  return draft
}

function MarksTable({ grid, groupId, attemptId }: { grid: MarksGrid; groupId: string; attemptId: string }) {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState<Record<string, string>>(() => initialDraft(grid))

  const save = useMutation({
    mutationFn: (g: MarksGrid) => {
      const entries = []
      for (const row of g.rows) {
        for (const col of g.columns) {
          if (!col.can_edit) continue
          const value = draft[key(row.student_id, col.evaluator_role, col.co_code)]
          if (value === "" || value === undefined) continue
          const saved = row.marks[`${col.evaluator_role}:${col.co_code}`]
          if (saved !== undefined && Number(saved) === Number(value)) continue
          entries.push({ student_id: row.student_id, evaluator_role: col.evaluator_role, co_code: col.co_code, marks: value })
        }
      }
      if (entries.length === 0) return Promise.resolve(g)
      return fydpApi.saveMarks(attemptId, entries)
    },
    onSuccess: (g) => {
      queryClient.setQueryData(["fydp", "marks", attemptId], g)
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group", groupId] })
      toast.success("Marks saved")
    },
  })

  const editable = grid.columns.some((c) => c.can_edit)
  const roles: EvaluatorRole[] = ["SUPERVISOR", "EXAMINER"]
  const colsFor = (role: EvaluatorRole) => grid.columns.filter((c) => c.evaluator_role === role)
  const pass = Number(grid.pass_mark)

  function sum(studentId: string, role?: EvaluatorRole) {
    return grid.columns
      .filter((c) => !role || c.evaluator_role === role)
      .reduce((acc, c) => acc + (Number(draft[key(studentId, c.evaluator_role, c.co_code)]) || 0), 0)
  }

  function copyFirstRow() {
    const first = grid.rows[0]
    if (!first) return
    const next = { ...draft }
    for (const row of grid.rows.slice(1)) {
      for (const col of grid.columns) {
        if (!col.can_edit) continue
        next[key(row.student_id, col.evaluator_role, col.co_code)] = draft[key(first.student_id, col.evaluator_role, col.co_code)]
      }
    }
    setDraft(next)
  }

  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <p className="text-muted-foreground">
            {PHASE_LABEL[grid.phase]}: {grid.total_marks} marks; at least {grid.pass_mark} to progress.
            {grid.locked && <span className="ml-2 inline-flex items-center gap-1"><Lock className="h-3.5 w-3.5" /> Decided: marks are locked.</span>}
            {!grid.locked && !editable && " You can view these marks; only the assigned evaluators enter them."}
          </p>
          {editable && !grid.locked && (
            <div className="flex gap-2">
              {grid.rows.length > 1 && (
                <Button size="sm" variant="outline" onClick={copyFirstRow}>
                  <Copy /> Same as first member
                </Button>
              )}
              <Button size="sm" disabled={save.isPending} onClick={() => save.mutate(grid)}>
                {save.isPending ? <Loader2 className="animate-spin" /> : <Save />} Save marks
              </Button>
            </div>
          )}
        </div>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead rowSpan={2}>Student</TableHead>
                {roles.map((r) => (
                  <TableHead key={r} colSpan={colsFor(r).length} className="border-l text-center">
                    {r === "SUPERVISOR" ? "Supervisor" : "Examiner"}
                  </TableHead>
                ))}
                <TableHead rowSpan={2} className="border-l text-right">Total</TableHead>
              </TableRow>
              <TableRow>
                {roles.flatMap((r) =>
                  colsFor(r).map((c, i) => (
                    <TableHead key={`${r}:${c.co_code}`} className={cn("text-center text-xs", i === 0 && "border-l")}>
                      {c.co_code}
                      <div className="font-normal text-muted-foreground">{c.po_code} · /{Number(c.max_marks)}</div>
                    </TableHead>
                  )),
                )}
              </TableRow>
            </TableHeader>
            <TableBody>
              {grid.rows.map((row) => {
                const total = sum(row.student_id)
                return (
                  <TableRow key={row.student_id}>
                    <TableCell className="whitespace-nowrap">
                      <div className="font-medium">{row.student_id_number}</div>
                      <div className="text-xs text-muted-foreground">{row.full_name}</div>
                    </TableCell>
                    {roles.flatMap((r) =>
                      colsFor(r).map((c, i) => {
                        const k = key(row.student_id, r, c.co_code)
                        const value = draft[k] ?? ""
                        const over = value !== "" && Number(value) > Number(c.max_marks)
                        return (
                          <TableCell key={k} className={cn("p-1", i === 0 && "border-l")}>
                            <Input
                              type="number"
                              inputMode="decimal"
                              min={0}
                              max={Number(c.max_marks)}
                              step={0.25}
                              value={value}
                              disabled={!c.can_edit || grid.locked}
                              aria-label={`${row.student_id_number} ${r.toLowerCase()} ${c.co_code}`}
                              aria-invalid={over}
                              onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
                              className="h-8 w-16 text-center tabular-nums"
                            />
                          </TableCell>
                        )
                      }),
                    )}
                    <TableCell className="border-l text-right">
                      <span className={cn("font-semibold tabular-nums", total < pass ? "text-destructive" : "text-emerald-700 dark:text-emerald-400")}>
                        {total.toFixed(2).replace(/\.00$/, "")}
                      </span>
                      <span className="text-xs text-muted-foreground"> / {Number(grid.total_marks)}</span>
                      <div className="text-xs text-muted-foreground">
                        {sum(row.student_id, "SUPERVISOR").toFixed(1)} + {sum(row.student_id, "EXAMINER").toFixed(1)}
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  )
}
