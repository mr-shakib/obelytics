"use client"

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, CheckCircle2 } from "lucide-react"
import { toast } from "sonner"

import { fydpApi } from "@/app/(dashboard)/fydp/api"
import { DeliverableList } from "@/app/(dashboard)/fydp/deliverable-list"
import { ProgressTimeline } from "@/app/(dashboard)/fydp/groups/[id]/progress-timeline"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useAuthStore } from "@/lib/stores/auth-store"
import { useI18n } from "@/lib/i18n"

export function MyFYDPClient() {
  const { t } = useI18n()
  const f = t.student.fydp
  const queryClient = useQueryClient()
  const linkedStudentId = useAuthStore((s) => s.user?.linked_student_id ?? null)
  const { data: group, isLoading } = useQuery({ queryKey: ["fydp", "me"], queryFn: fydpApi.myGroup })
  const { data: policy } = useQuery({ queryKey: ["fydp", "policy"], queryFn: fydpApi.policy, enabled: !!group })

  if (isLoading) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-32 w-full" />
      </div>
    )
  }
  if (!group) {
    return (
      <div className="space-y-2">
        <h1 className="text-2xl font-bold tracking-tight">{f.title}</h1>
        <p className="text-sm text-muted-foreground">{f.none}</p>
      </div>
    )
  }

  const decided = group.attempts.filter((a) => a.decision_note && a.outcome !== "OPEN").at(-1)
  const myMarks = group.phase_marks.filter((p) => p.student_id === linkedStudentId)
  const open = group.stage !== "COMPLETED" && group.stage !== "WITHDRAWN"

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{f.title}</h1>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <span className="font-medium">{group.code}</span>
          <span className="text-muted-foreground">· {group.title}</span>
          <Badge variant={group.stage === "COMPLETED" ? "default" : "secondary"}>{f.checkpoints[group.stage]}</Badge>
        </div>
      </div>

      <Card>
        <CardContent className="grid gap-4 pt-6 text-sm sm:grid-cols-3">
          <div>
            <div className="text-xs text-muted-foreground">{f.supervisor}</div>
            <div>{group.supervisor?.full_name ?? "–"}</div>
            {group.co_supervisor && (
              <div className="text-xs text-muted-foreground">{f.coSupervisor}: {group.co_supervisor.full_name}</div>
            )}
          </div>
          <div className="sm:col-span-2">
            <div className="text-xs text-muted-foreground">{f.members}</div>
            <div>
              {group.members.filter((m) => m.status === "ACTIVE").map((m) => `${m.full_name} (${m.student_id_number})`).join(", ")}
            </div>
          </div>
        </CardContent>
      </Card>

      <ProgressTimeline group={group} labels={f.checkpoints} />

      {group.gate && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{f.nextSteps}</CardTitle>
          </CardHeader>
          <CardContent className="text-sm">
            {group.gate.passed ? (
              <p className="flex items-center gap-2 text-emerald-700 dark:text-emerald-400">
                <CheckCircle2 className="h-4 w-4" /> {f.ready}
              </p>
            ) : (
              <ul className="space-y-1">
                {group.gate.blockers.map((b) => (
                  <li key={b} className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" /> {b}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      )}

      {decided && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">
              {f.boardNote} · {f.checkpoints[decided.checkpoint]} · {f.outcomes[decided.outcome]}
            </CardTitle>
          </CardHeader>
          <CardContent className="whitespace-pre-line text-sm">{decided.decision_note}</CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">{f.marksTitle}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1 text-sm">
          {myMarks.length === 0 ? (
            <p className="text-muted-foreground">{f.noMarks}</p>
          ) : (
            myMarks.map((m) => (
              <p key={m.attempt_id}>
                <span className="font-medium">{f.phases[m.phase]}</span>{" "}
                <span className="text-muted-foreground">({f.outcomes[m.outcome]})</span>:{" "}
                {f.marksLine(fmt(m.supervisor_total), fmt(m.examiner_total), fmt(m.total), fmt(m.total_marks))}
              </p>
            ))
          )}
        </CardContent>
      </Card>

      {policy && (
        <div className="space-y-3">
          <div>
            <h2 className="text-lg font-semibold">{f.deliverables}</h2>
            <p className="text-sm text-muted-foreground">{f.deliverablesNote}</p>
            <p className="text-xs text-muted-foreground">
              {f.integrity(fmt(policy.rules.plagiarism_max_pct), fmt(policy.rules.ai_content_max_pct))}
            </p>
          </div>
          <DeliverableList
            policy={policy}
            deliverables={group.deliverables}
            labels={f.deliverable}
            checkpointLabel={(c) => f.checkpoints[c] ?? c}
            onSubmit={open ? async (phase, code, url) => {
              await fydpApi.mySubmit({ phase, code, url })
              toast.success(f.submitted)
              await queryClient.invalidateQueries({ queryKey: ["fydp", "me"] })
            } : undefined}
          />
        </div>
      )}
    </div>
  )
}

function fmt(value: string) {
  const n = Number(value)
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0$/, "")
}
