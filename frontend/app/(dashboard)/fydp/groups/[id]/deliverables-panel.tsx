"use client"

import { useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import { type GroupDetail, type Policy, fydpApi } from "../../api"
import { DeliverableList } from "../../deliverable-list"

export function DeliverablesPanel({ group, policy }: { group: GroupDetail; policy: Policy }) {
  const queryClient = useQueryClient()
  const canAct = group.is_supervisor || group.can_manage
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["fydp", "group", group.id] })

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        Students submit links from their portal. {canAct
          ? "As supervisor you accept each deliverable, or return it with a comment; a checkpoint needs its deliverables accepted."
          : "The supervisor accepts or returns each one."}
      </p>
      <DeliverableList
        policy={policy}
        deliverables={group.deliverables}
        onSubmit={canAct ? async (phase, code, url) => {
          await fydpApi.submitDeliverable(group.id, { phase, code, url })
          toast.success("Link saved")
          await refresh()
        } : undefined}
        onReview={canAct ? async (d, status, comment) => {
          await fydpApi.reviewDeliverable(d.id, status, comment)
          toast.success(status === "ACCEPTED" ? "Accepted" : "Returned to the group")
          await refresh()
        } : undefined}
      />
    </div>
  )
}
