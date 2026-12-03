"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

import { STAGE_LABEL, fydpApi, stageVariant } from "../../api"
import { CheckpointCard } from "./checkpoint-card"
import { DeliverablesPanel } from "./deliverables-panel"
import { MarksPanel } from "./marks-panel"
import { MeetingsPanel } from "./meetings-panel"
import { MembersPanel, ResearchPanel } from "./members-panel"
import { ProgressTimeline } from "./progress-timeline"
import { ReadinessPanel } from "./readiness-panel"

export function GroupClient({ groupId }: { groupId: string }) {
  const { data: group, isLoading } = useQuery({
    queryKey: ["fydp", "group", groupId],
    queryFn: () => fydpApi.group(groupId),
  })
  const { data: policy } = useQuery({ queryKey: ["fydp", "policy"], queryFn: fydpApi.policy })

  if (isLoading || !policy) {
    return (
      <div className="max-w-6xl space-y-4">
        <Skeleton className="h-10 w-80" />
        <Skeleton className="h-32 w-full" />
      </div>
    )
  }
  if (!group) return <p className="text-sm text-muted-foreground">Group not found.</p>

  const current = group.attempts.find((a) => a.id === group.current_attempt_id) ?? null
  const hasPreDefense = group.attempts.some((a) => a.checkpoint === "PRE_DEFENSE")
  const activeMembers = group.members.filter((m) => m.status === "ACTIVE")

  return (
    <div className="max-w-6xl space-y-6">
      <div>
        <Link href="/fydp" className="mb-2 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> FYDP
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-2xl font-bold tracking-tight">{group.code}</h1>
            <p className="text-muted-foreground">{group.title}</p>
          </div>
          <Badge variant={stageVariant(group.stage)} className="text-sm">{STAGE_LABEL[group.stage]}</Badge>
        </div>
      </div>

      <Card>
        <CardContent className="grid gap-4 pt-6 text-sm sm:grid-cols-3">
          <div>
            <div className="text-xs text-muted-foreground">Supervisor</div>
            <div>{group.supervisor?.full_name ?? "Not assigned"}</div>
            {group.co_supervisor && (
              <div className="text-xs text-muted-foreground">Co-supervisor: {group.co_supervisor.full_name}</div>
            )}
          </div>
          <div>
            <div className="text-xs text-muted-foreground">Members</div>
            <div>{activeMembers.map((m) => m.student_id_number).join(", ") || "None"}</div>
          </div>
          <div>
            <div className="text-xs text-muted-foreground">Guidebook</div>
            <div>v{group.policy_version}</div>
          </div>
          {group.problem_statement && (
            <div className="sm:col-span-3">
              <div className="text-xs text-muted-foreground">Problem statement</div>
              <p className="whitespace-pre-line">{group.problem_statement}</p>
            </div>
          )}
        </CardContent>
      </Card>

      <ProgressTimeline group={group} />

      {current && group.gate && <CheckpointCard group={group} attempt={current} gate={group.gate} policy={policy} />}

      <Tabs defaultValue="marks">
        <TabsList className="flex-wrap">
          <TabsTrigger value="marks">Marks</TabsTrigger>
          <TabsTrigger value="deliverables">Deliverables ({group.deliverables.length})</TabsTrigger>
          <TabsTrigger value="supervision">Supervision ({group.meetings.length})</TabsTrigger>
          {hasPreDefense && <TabsTrigger value="readiness">Pre-Defense readiness</TabsTrigger>}
          <TabsTrigger value="members">Members</TabsTrigger>
          <TabsTrigger value="research">Research ({group.research_outputs.length})</TabsTrigger>
        </TabsList>
        <TabsContent value="marks" className="pt-4">
          <MarksPanel group={group} policy={policy} />
        </TabsContent>
        <TabsContent value="deliverables" className="pt-4">
          <DeliverablesPanel group={group} policy={policy} />
        </TabsContent>
        <TabsContent value="supervision" className="pt-4">
          <MeetingsPanel group={group} policy={policy} />
        </TabsContent>
        {hasPreDefense && (
          <TabsContent value="readiness" className="pt-4">
            <ReadinessPanel group={group} policy={policy} />
          </TabsContent>
        )}
        <TabsContent value="members" className="pt-4">
          <MembersPanel group={group} />
        </TabsContent>
        <TabsContent value="research" className="pt-4">
          <ResearchPanel group={group} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
