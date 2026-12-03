"use client"

import { useState } from "react"
import { Check, ExternalLink, Link2, Loader2, Undo2 } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"

import { CHECKPOINT_LABEL, type Deliverable, type DeliverableRule, type Phase, type Policy } from "./api"

export type DeliverableLabels = {
  notSubmitted: string
  submitted: string
  accepted: string
  returned: string
  neededFor: (checkpoint: string) => string
  addLink: string
  replaceLink: string
  linkPlaceholder: string
  save: string
  cancel: string
  open: string
}

export const DELIVERABLE_LABELS_EN: DeliverableLabels = {
  notSubmitted: "Not submitted",
  submitted: "Submitted",
  accepted: "Accepted",
  returned: "Returned",
  neededFor: (c) => `needed for ${c}`,
  addLink: "Add link",
  replaceLink: "Replace link",
  linkPlaceholder: "https://… (Google Drive, OneDrive, GitHub)",
  save: "Save",
  cancel: "Cancel",
  open: "Open",
}

export function DeliverableList({
  policy,
  deliverables,
  onSubmit,
  onReview,
  phases,
  labels = DELIVERABLE_LABELS_EN,
  checkpointLabel = (c: string) => CHECKPOINT_LABEL[c as keyof typeof CHECKPOINT_LABEL] ?? c,
}: {
  policy: Policy
  deliverables: Deliverable[]
  onSubmit?: (phase: Phase, code: string, url: string) => Promise<unknown>
  onReview?: (deliverable: Deliverable, status: "ACCEPTED" | "RETURNED", comment: string | null) => Promise<unknown>
  phases?: Phase[]
  labels?: DeliverableLabels
  checkpointLabel?: (c: string) => string
}) {
  const shownPhases = policy.rules.phases.filter((p) => !phases || phases.includes(p.code))
  return (
    <div className="space-y-4">
      {shownPhases.map((phase) => (
        <Card key={phase.code}>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{phase.name}</CardTitle>
          </CardHeader>
          <CardContent className="divide-y p-0">
            {phase.deliverables.map((rule) => (
              <DeliverableRow
                key={rule.code}
                phase={phase.code}
                rule={rule}
                row={deliverables.find((d) => d.phase === phase.code && d.code === rule.code)}
                onSubmit={onSubmit}
                onReview={onReview}
                labels={labels}
                checkpointLabel={checkpointLabel}
              />
            ))}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}

function DeliverableRow({ phase, rule, row, onSubmit, onReview, labels, checkpointLabel }: {
  phase: Phase
  rule: DeliverableRule
  row?: Deliverable
  onSubmit?: (phase: Phase, code: string, url: string) => Promise<unknown>
  onReview?: (deliverable: Deliverable, status: "ACCEPTED" | "RETURNED", comment: string | null) => Promise<unknown>
  labels: DeliverableLabels
  checkpointLabel: (c: string) => string
}) {
  const [editing, setEditing] = useState(false)
  const [url, setUrl] = useState(row?.url ?? "")
  const [returning, setReturning] = useState(false)
  const [comment, setComment] = useState("")
  const [busy, setBusy] = useState(false)

  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    try {
      await fn()
      setEditing(false)
      setReturning(false)
      setComment("")
    } catch {
      // the API layer has already shown the error
    } finally {
      setBusy(false)
    }
  }

  const status = row?.status
  return (
    <div className="space-y-2 px-6 py-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="font-medium">{rule.name}</div>
          <div className="text-xs text-muted-foreground">{labels.neededFor(checkpointLabel(rule.due))}</div>
          {rule.items.length > 0 && (
            <div className="mt-1 text-xs text-muted-foreground">{rule.items.join(" · ")}</div>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Badge variant={status === "ACCEPTED" ? "default" : status === "RETURNED" ? "destructive" : status ? "secondary" : "outline"}>
            {status === "ACCEPTED" ? labels.accepted : status === "RETURNED" ? labels.returned : status ? labels.submitted : labels.notSubmitted}
          </Badge>
          {row && (
            <a href={row.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
              <ExternalLink className="h-3.5 w-3.5" /> {labels.open}
            </a>
          )}
        </div>
      </div>
      {row?.review_comment && (
        <p className="rounded-md bg-muted px-3 py-2 text-xs">{row.review_comment}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {onSubmit && !editing && (
          <Button size="sm" variant="outline" onClick={() => { setUrl(row?.url ?? ""); setEditing(true) }}>
            <Link2 /> {row ? labels.replaceLink : labels.addLink}
          </Button>
        )}
        {onReview && row && row.status === "SUBMITTED" && !returning && (
          <>
            <Button size="sm" disabled={busy} onClick={() => run(() => onReview(row, "ACCEPTED", null))}>
              <Check /> Accept
            </Button>
            <Button size="sm" variant="outline" onClick={() => setReturning(true)}>
              <Undo2 /> Return
            </Button>
          </>
        )}
        {onReview && row && row.status === "ACCEPTED" && (
          <Button size="sm" variant="ghost" onClick={() => setReturning(true)}>
            <Undo2 /> Return
          </Button>
        )}
      </div>
      {editing && onSubmit && (
        <div className="flex flex-wrap gap-2">
          <Input className="min-w-64 flex-1" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={labels.linkPlaceholder} />
          <Button size="sm" disabled={busy || !/^https?:\/\/.{4,}/.test(url)} onClick={() => run(() => onSubmit(phase, rule.code, url.trim()))}>
            {busy && <Loader2 className="animate-spin" />} {labels.save}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{labels.cancel}</Button>
        </div>
      )}
      {returning && onReview && row && (
        <div className="flex flex-wrap gap-2">
          <Input className="min-w-64 flex-1" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="What needs to change?" />
          <Button size="sm" variant="destructive" disabled={busy || !comment.trim()} onClick={() => run(() => onReview(row, "RETURNED", comment.trim()))}>
            {busy && <Loader2 className="animate-spin" />} Return
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setReturning(false)}>Cancel</Button>
        </div>
      )}
    </div>
  )
}
