"use client"

import { useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { AlertTriangle, CheckCircle2, ChevronRight } from "lucide-react"

import { PageHeader } from "@/components/shared/page-header"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { usePermission } from "@/hooks/use-permission"
import { useAppStore } from "@/lib/stores/app-store"
import { cn } from "@/lib/utils"

import { type Stage, STAGE_LABEL, fydpApi, stageVariant } from "./api"
import { BoardsPanel } from "./boards-panel"
import { GuidebookPanel } from "./guidebook-panel"
import { NewGroupDialog } from "./new-group-dialog"

const STAGES: Stage[] = ["PROPOSAL", "TITLE_DEFENSE", "PHASE_I", "PRE_DEFENSE", "FINAL_DEFENSE", "COMPLETED"]

export function FYDPClient() {
  const router = useRouter()
  const canManage = usePermission("fydp.manage")
  const canReadAll = usePermission("fydp.read") || canManage
  const activeProgramId = useAppStore((s) => s.activeProgramId)
  const [stage, setStage] = useState<Stage | null>(null)
  const [q, setQ] = useState("")

  const { data: policy } = useQuery({ queryKey: ["fydp", "policy"], queryFn: fydpApi.policy })
  const { data: groups = [], isLoading } = useQuery({
    queryKey: ["fydp", "groups", activeProgramId ?? ""],
    queryFn: () => fydpApi.groups({ program_id: activeProgramId }),
  })

  const counts = new Map<Stage, number>()
  for (const g of groups) counts.set(g.stage, (counts.get(g.stage) ?? 0) + 1)
  const needle = q.trim().toLowerCase()
  const shown = groups.filter(
    (g) =>
      (stage === null || g.stage === stage) &&
      (!needle || g.code.toLowerCase().includes(needle) || g.title.toLowerCase().includes(needle) ||
        (g.supervisor?.full_name ?? "").toLowerCase().includes(needle)),
  )

  return (
    <div className="max-w-6xl space-y-6">
      <PageHeader
        title="Final Year Design Project"
        description={
          policy
            ? `FYDP Guidebook v${policy.version} · ${policy.phases.map((p) => `${p.name} ${p.total_marks}`).join(" → ")} marks · ${policy.rules.pass_threshold_pct}% to progress`
            : "Groups, boards and phase progression"
        }
        actions={canManage ? <NewGroupDialog /> : undefined}
      />

      <Tabs defaultValue="groups">
        <TabsList>
          <TabsTrigger value="groups">{canReadAll ? "Groups" : "My groups"} ({groups.length})</TabsTrigger>
          <TabsTrigger value="boards">Boards</TabsTrigger>
          <TabsTrigger value="guidebook">Guidebook & OBE</TabsTrigger>
        </TabsList>

        <TabsContent value="groups" className="space-y-4 pt-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {STAGES.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setStage(stage === s ? null : s)}
                className={cn(
                  "rounded-lg border p-3 text-left transition-colors hover:bg-muted",
                  stage === s && "border-primary bg-muted",
                )}
              >
                <div className="text-xs text-muted-foreground">{STAGE_LABEL[s]}</div>
                <div className="text-2xl font-semibold tabular-nums">{counts.get(s) ?? 0}</div>
              </button>
            ))}
          </div>

          <Input
            className="max-w-sm"
            placeholder="Search by code, title or supervisor"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />

          <Card>
            <CardContent className="p-0">
              {isLoading ? (
                <div className="space-y-2 p-4">
                  <Skeleton className="h-8 w-full" />
                  <Skeleton className="h-8 w-full" />
                </div>
              ) : shown.length === 0 ? (
                <p className="p-6 text-sm text-muted-foreground">
                  {groups.length === 0
                    ? canManage
                      ? "No FYDP groups yet. Create the first one with “New group”."
                      : "You don't supervise or examine any FYDP group yet."
                    : "No group matches."}
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Group</TableHead>
                      <TableHead>Supervisor</TableHead>
                      <TableHead className="text-right">Members</TableHead>
                      <TableHead>Stage</TableHead>
                      <TableHead>Gate</TableHead>
                      <TableHead className="w-8" />
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {shown.map((g) => (
                      <TableRow
                        key={g.id}
                        className="cursor-pointer"
                        onClick={(e) => {
                          if ((e.target as HTMLElement).closest("a")) return
                          router.push(`/fydp/groups/${g.id}`)
                        }}
                      >
                        <TableCell className="max-w-md">
                          <Link href={`/fydp/groups/${g.id}`} className="font-medium text-primary hover:underline">
                            {g.code}
                          </Link>
                          <div className="truncate text-xs text-muted-foreground">{g.title}</div>
                        </TableCell>
                        <TableCell className="text-sm">
                          {g.supervisor?.full_name ?? <span className="text-muted-foreground">Not assigned</span>}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{g.member_count}</TableCell>
                        <TableCell>
                          <Badge variant={stageVariant(g.stage)}>{STAGE_LABEL[g.stage]}</Badge>
                          {g.current_attempt_no && g.current_attempt_no > 1 && (
                            <span className="ml-1 text-xs text-muted-foreground">try {g.current_attempt_no}</span>
                          )}
                        </TableCell>
                        <TableCell>
                          {g.blocker_count === null ? null : g.blocker_count === 0 ? (
                            <span className="inline-flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-400">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Ready for decision
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
                              <AlertTriangle className="h-3.5 w-3.5" /> {g.blocker_count} open item{g.blocker_count === 1 ? "" : "s"}
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="w-8 text-muted-foreground">
                          <ChevronRight className="h-4 w-4" />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="boards" className="pt-4">
          <BoardsPanel canManage={canManage} />
        </TabsContent>

        <TabsContent value="guidebook" className="pt-4">
          {policy ? <GuidebookPanel policy={policy} canManage={canManage} /> : <Skeleton className="h-40 w-full" />}
        </TabsContent>
      </Tabs>
    </div>
  )
}
