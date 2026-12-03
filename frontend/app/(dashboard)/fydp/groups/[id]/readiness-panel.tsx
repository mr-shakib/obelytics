"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Loader2, Save } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

import { type GroupDetail, OUTCOME_LABEL, type Policy, type Readiness, fydpApi } from "../../api"

/** The Pre-Defense readiness gate: checklist, plagiarism and AI-content percentages. */
export function ReadinessPanel({ group, policy }: { group: GroupDetail; policy: Policy }) {
  const attempts = group.attempts.filter((a) => a.checkpoint === "PRE_DEFENSE")
  const attempt = attempts.find((a) => a.outcome === "OPEN") ?? attempts.at(-1)!
  const { data, isLoading, dataUpdatedAt } = useQuery({
    queryKey: ["fydp", "readiness", attempt.id],
    queryFn: () => fydpApi.readiness(attempt.id),
  })
  if (isLoading) return <Skeleton className="h-40 w-full" />
  return (
    <ReadinessForm
      key={`${attempt.id}:${dataUpdatedAt}`}
      group={group}
      policy={policy}
      attemptId={attempt.id}
      attemptLabel={`Attempt ${attempt.attempt_no} · ${OUTCOME_LABEL[attempt.outcome]}`}
      locked={attempt.outcome !== "OPEN"}
      saved={data ?? null}
    />
  )
}

function ReadinessForm({ group, policy, attemptId, attemptLabel, locked, saved }: {
  group: GroupDetail
  policy: Policy
  attemptId: string
  attemptLabel: string
  locked: boolean
  saved: Readiness | null
}) {
  const queryClient = useQueryClient()
  const r = policy.rules
  const [checklist, setChecklist] = useState<Record<string, boolean>>(saved?.checklist ?? {})
  const [plagiarism, setPlagiarism] = useState(saved?.plagiarism_pct ? String(Number(saved.plagiarism_pct)) : "")
  const [ai, setAi] = useState(saved?.ai_content_pct ? String(Number(saved.ai_content_pct)) : "")
  const [reportUrl, setReportUrl] = useState(saved?.report_url ?? "")

  const save = useMutation({
    mutationFn: () => fydpApi.saveReadiness(attemptId, {
      checklist,
      plagiarism_pct: plagiarism || null,
      ai_content_pct: ai || null,
      report_url: reportUrl.trim() || null,
    }),
    onSuccess: () => {
      toast.success("Readiness check saved")
      void queryClient.invalidateQueries({ queryKey: ["fydp", "readiness", attemptId] })
      void queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })
    },
  })

  const overPlag = plagiarism !== "" && Number(plagiarism) >= Number(r.plagiarism_max_pct)
  const overAi = ai !== "" && Number(ai) >= Number(r.ai_content_max_pct)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Pre-Defense readiness <span className="font-normal text-muted-foreground">· {attemptLabel}</span></CardTitle>
        <CardDescription>
          Recorded by the Pre-Defense board. Enter the similarity and AI-content figures from the university&apos;s
          checking tool and link its report; Obelytics does not run the check itself.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1.5">
          {r.readiness_checklist.map((item) => (
            <label key={item} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="h-4 w-4 accent-primary"
                checked={!!checklist[item]}
                disabled={locked}
                onChange={(e) => setChecklist({ ...checklist, [item]: e.target.checked })}
              />
              {item}
            </label>
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="space-y-2">
            <Label htmlFor="plag">Plagiarism % (under {r.plagiarism_max_pct})</Label>
            <Input id="plag" type="number" min={0} max={100} step={0.01} value={plagiarism} disabled={locked}
              aria-invalid={overPlag} onChange={(e) => setPlagiarism(e.target.value)}
              className={cn(overPlag && "border-destructive")} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="ai">AI-related content % (under {r.ai_content_max_pct})</Label>
            <Input id="ai" type="number" min={0} max={100} step={0.01} value={ai} disabled={locked}
              aria-invalid={overAi} onChange={(e) => setAi(e.target.value)}
              className={cn(overAi && "border-destructive")} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="report">Report link</Label>
            <Input id="report" value={reportUrl} disabled={locked} onChange={(e) => setReportUrl(e.target.value)} placeholder="https://…" />
          </div>
        </div>
        {!locked && (
          <Button size="sm" disabled={save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? <Loader2 className="animate-spin" /> : <Save />} Save readiness check
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
