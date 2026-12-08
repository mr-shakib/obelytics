"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, CalendarDays, FileCheck2, Plus, Users } from "lucide-react"
import { toast } from "sonner"
import { PageHeader } from "@/components/shared/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { formatDate } from "@/components/iqac/badges"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import { MEETING_TYPE_LABELS, iqacApi, type MeetingInput, type MeetingSummary } from "@/lib/api/iqac"
import { MeetingFormDialog } from "./meeting-form"

function MeetingRow({ m }: { m: MeetingSummary }) {
  return (
    <li>
      <Link href={`/iqac/meetings/${m.id}`} className="flex flex-wrap items-center gap-x-6 gap-y-2 p-4 hover:bg-muted/50">
        <div className="w-28 shrink-0 text-sm">
          <p className="font-medium">{formatDate(m.held_on)}</p>
          <p className="text-xs text-muted-foreground">{MEETING_TYPE_LABELS[m.meeting_type]}</p>
        </div>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{m.title}</p>
          {m.location && <p className="text-sm text-muted-foreground">{m.location}</p>}
        </div>
        <div className="flex items-center gap-4 text-sm text-muted-foreground">
          <span className="flex items-center gap-1" title="Attendees"><Users className="h-4 w-4" /> {m.attendees}</span>
          <span title="Decisions on the CQI register">
            {m.decisions} decision{m.decisions === 1 ? "" : "s"}
            {m.open_decisions > 0 && <span className="text-foreground">, {m.open_decisions} open</span>}
          </span>
          {m.status === "FINALIZED" ? (
            <Badge variant="outline" className="gap-1 font-normal"><FileCheck2 className="h-3 w-3" /> Minutes final</Badge>
          ) : (
            <Badge variant="outline" className="font-normal border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-300">
              Minutes open
            </Badge>
          )}
        </div>
      </Link>
    </li>
  )
}

/** IQAC and quality meetings: agenda, attendance, minutes and the decisions taken. */
export function MeetingsClient() {
  const router = useRouter()
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const [scheduling, setScheduling] = useState(false)
  const { data: meetings = [], isLoading, error } = useQuery({ queryKey: iqacKeys.meetings, queryFn: iqacApi.meetings })
  const create = useMutation({
    mutationFn: (input: MeetingInput) => iqacApi.createMeeting(input),
    onSuccess: (m) => {
      toast.success("Meeting scheduled")
      qc.invalidateQueries({ queryKey: iqacKeys.meetings })
      router.push(`/iqac/meetings/${m.id}`)
    },
  })

  const open = meetings.filter((m) => m.status === "SCHEDULED").sort((a, b) => a.held_on.localeCompare(b.held_on))
  const done = meetings.filter((m) => m.status === "FINALIZED")

  return (
    <div className="space-y-6">
      <PageHeader
        title="Meetings"
        description="IQAC committee and quality meetings. Decisions go straight onto the CQI register; final minutes are filed in the evidence vault."
        actions={me?.can_manage_cqi ? (
          <Button size="sm" onClick={() => setScheduling(true)}><Plus /> Schedule meeting</Button>
        ) : undefined}
      />

      {isLoading ? (
        <div className="h-32 animate-pulse rounded-lg bg-muted" />
      ) : error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the meetings</AlertTitle>
          <AlertDescription>{(error as Error).message}</AlertDescription>
        </Alert>
      ) : meetings.length === 0 ? (
        <Card>
          <CardContent className="flex items-center gap-3 pt-6 text-sm text-muted-foreground">
            <CalendarDays className="h-5 w-5" />
            No meetings recorded yet.
          </CardContent>
        </Card>
      ) : (
        <>
          {open.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-sm font-medium text-muted-foreground">Upcoming, or minutes still being written</h2>
              <ul className="divide-y rounded-lg border">{open.map((m) => <MeetingRow key={m.id} m={m} />)}</ul>
            </section>
          )}
          {done.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-sm font-medium text-muted-foreground">Held, minutes final</h2>
              <ul className="divide-y rounded-lg border">{done.map((m) => <MeetingRow key={m.id} m={m} />)}</ul>
            </section>
          )}
        </>
      )}

      {scheduling && (
        <MeetingFormDialog open={scheduling} onOpenChange={setScheduling} saving={create.isPending}
          onSave={(input) => create.mutate(input)} />
      )}
    </div>
  )
}
