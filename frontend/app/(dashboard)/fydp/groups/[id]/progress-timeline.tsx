"use client"

import { Check, Circle, RotateCcw } from "lucide-react"

import { cn } from "@/lib/utils"

import { CHECKPOINTS, CHECKPOINT_LABEL, type GroupDetail, OUTCOME_LABEL } from "../../api"

/** The five decision points of the guidebook's progression model (Figure 1). */
export function ProgressTimeline({ group, labels = CHECKPOINT_LABEL }: {
  group: GroupDetail
  labels?: Record<string, string>
}) {
  const currentIndex =
    group.stage === "COMPLETED" ? CHECKPOINTS.length : CHECKPOINTS.indexOf(group.stage as never)
  return (
    <ol className="grid gap-2 sm:grid-cols-5">
      {CHECKPOINTS.map((cp, i) => {
        const attempts = group.attempts.filter((a) => a.checkpoint === cp)
        const done = attempts.some((a) => a.outcome === "APPROVED")
        const current = i === currentIndex
        const retries = attempts.filter((a) => !["OPEN", "APPROVED"].includes(a.outcome))
        return (
          <li
            key={cp}
            className={cn(
              "rounded-lg border p-3",
              current && "border-primary bg-primary/5",
              done && "bg-muted/40",
            )}
          >
            <div className="flex items-center gap-2">
              <span
                className={cn(
                  "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs",
                  done && "border-emerald-600 bg-emerald-600 text-white",
                  current && !done && "border-primary text-primary",
                )}
              >
                {done ? <Check className="h-3.5 w-3.5" /> : current ? <Circle className="h-2.5 w-2.5 fill-current" /> : i + 1}
              </span>
              <span className={cn("text-sm font-medium", !done && !current && "text-muted-foreground")}>
                {labels[cp] ?? CHECKPOINT_LABEL[cp]}
              </span>
            </div>
            {retries.length > 0 && (
              <p className="mt-1 flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
                <RotateCcw className="h-3 w-3" />
                {retries.map((a) => OUTCOME_LABEL[a.outcome]).join(", ")}
              </p>
            )}
            {current && attempts.length > 0 && (
              <p className="mt-1 text-xs text-muted-foreground">
                Attempt {attempts[attempts.length - 1].attempt_no}
              </p>
            )}
          </li>
        )
      })}
    </ol>
  )
}
