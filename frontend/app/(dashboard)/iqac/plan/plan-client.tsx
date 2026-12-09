"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, CheckCircle2, Lightbulb, Loader2, Lock, Plus } from "lucide-react"
import { toast } from "sonner"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { DepartmentPicker } from "@/components/iqac/department-picker"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { ACTIVITY_STATUS_META, ActivityStatusBadge, PlanStatusBadge, formatDate } from "@/components/iqac/badges"
import { SectionHeader, type DepartmentScope } from "@/components/iqac/structure"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import {
  iqacApi, type Activity, type ActivityInput, type ActivityStatus, type PlanCounts, type PlanDetail, type PlanFilters,
} from "@/lib/api/iqac"
import { cn } from "@/lib/utils"
import { ActivityFormDialog } from "./activity-form"
import { ActivitySheet } from "./activity-sheet"

const ALL = "__all__"

function academicYearNow() {
  const now = new Date()
  const start = now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1
  return `${start}-${start + 1}`
}

function yearEnd(academicYear: string) {
  const end = Number(academicYear.slice(0, 4)) + 1
  return `${end}-06-30`
}

function NewPlanDialog({ onCreated }: { onCreated: (id: string) => void }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [year, setYear] = useState(academicYearNow)
  const [title, setTitle] = useState(`IQAC Annual Plan ${academicYearNow()}`)
  const [description, setDescription] = useState("")
  const create = useMutation({
    mutationFn: () => iqacApi.createPlan({ title: title.trim(), academic_year: year.trim(), description: description.trim() || undefined }),
    onSuccess: (plan) => {
      toast.success("Plan created")
      qc.invalidateQueries({ queryKey: iqacKeys.plans })
      setOpen(false)
      onCreated(plan.id)
    },
  })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <Plus /> New plan
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New annual plan</DialogTitle>
          <DialogDescription>One plan per academic year. It stays a draft until the IQAC Director approves it.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="plan-year">Academic year</Label>
            <Input id="plan-year" value={year} onChange={(e) => setYear(e.target.value)} placeholder="2026-2027" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="plan-title">Title</Label>
            <Input id="plan-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="plan-desc">Aims <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea id="plan-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={() => create.mutate()} disabled={create.isPending || !title.trim() || !/^\d{4}-\d{2,4}$/.test(year.trim())}>
            {create.isPending && <Loader2 className="animate-spin" />}
            Create
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function SuggestDialog({ plan }: { plan: PlanDetail }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [due, setDue] = useState(() => yearEnd(plan.academic_year))
  const { data: frameworks = [] } = useQuery({ queryKey: iqacKeys.frameworks(), queryFn: () => iqacApi.frameworks(), enabled: open })
  const [chosen, setChosen] = useState<string | null>(null)
  const framework = frameworks.find((f) => f.id === chosen) ?? frameworks.find((f) => f.code === "BAC") ?? frameworks[0]
  const suggest = useMutation({
    mutationFn: () => iqacApi.suggest(plan.id, framework!.id, due),
    onSuccess: (r) => {
      toast.success(r.created ? `Added ${r.created} activit${r.created === 1 ? "y" : "ies"}` : "Every gap already has an activity")
      qc.invalidateQueries({ queryKey: iqacKeys.all })
      setOpen(false)
    },
  })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <Lightbulb /> Plan for the gaps
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add an activity for every gap</DialogTitle>
          <DialogDescription>
            One activity for each criterion that is missing evidence, has only expired evidence or
            not enough of it, and that this plan doesn&apos;t already address. Assign owners afterwards.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          {framework && (
            <p className="text-sm">
              <span className="font-medium">{framework.code}</span>: {framework.missing + framework.expired + framework.partial} criteria
              need evidence, {framework.unplanned_gaps} of them with no activity yet.
            </p>
          )}
          {frameworks.length > 1 && (
            <Select value={framework?.id} onValueChange={(v) => v && setChosen(v as string)}>
              <SelectTrigger className="w-full"><SelectValue>{framework?.name}</SelectValue></SelectTrigger>
              <SelectContent>
                {frameworks.map((f) => <SelectItem key={f.id} value={f.id}>{f.name}</SelectItem>)}
              </SelectContent>
            </Select>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="suggest-due">Due date for the new activities</Label>
            <Input id="suggest-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={() => suggest.mutate()} disabled={!framework || !due || suggest.isPending}>
            {suggest.isPending && <Loader2 className="animate-spin" />}
            Add activities
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The plan's counts worked out for some of its activities (the server's rule). */
function countsOf(activities: Activity[]): PlanCounts {
  const c: PlanCounts = { total: activities.length, planned: 0, in_progress: 0, done: 0, cancelled: 0, overdue: 0, progress_pct: 0 }
  for (const a of activities) {
    if (a.status === "PLANNED") c.planned += 1
    else if (a.status === "IN_PROGRESS") c.in_progress += 1
    else if (a.status === "DONE") c.done += 1
    else if (a.status === "CANCELLED") c.cancelled += 1
    if (a.overdue) c.overdue += 1
  }
  const live = c.total - c.cancelled
  c.progress_pct = live ? Math.round((1000 * c.done) / live) / 10 : 0
  return c
}

function ProgressCard({ counts: c, label = "Plan completed" }: { counts: PlanCounts; label?: string }) {
  const live = Math.max(c.total - c.cancelled, 1)
  const segments = [
    { key: "done", value: c.done, className: "bg-emerald-500", label: "Done" },
    { key: "progress", value: c.in_progress, className: "bg-sky-500", label: "In progress" },
    { key: "planned", value: c.planned, className: "bg-muted-foreground/30", label: "Planned" },
  ]
  return (
    <Card>
      <CardContent className="flex flex-col gap-5 pt-6 md:flex-row md:items-center">
        <div className="md:w-48 shrink-0">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
          <p className="mt-1 text-4xl font-semibold tabular-nums">{c.progress_pct}%</p>
          <p className="text-sm text-muted-foreground">{c.done} of {c.total - c.cancelled} activities done</p>
        </div>
        <div className="flex-1 space-y-3">
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
            {segments.map((s) => s.value ? (
              <div key={s.key} className={s.className} style={{ width: `${(100 * s.value) / live}%` }} title={`${s.label}: ${s.value}`} />
            ) : null)}
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
            {segments.map((s) => (
              <span key={s.key} className="flex items-center gap-1.5">
                <span className={cn("h-2.5 w-2.5 rounded-full", s.className)} />
                {s.label} <span className="font-medium tabular-nums">{s.value}</span>
              </span>
            ))}
            <span className={cn("flex items-center gap-1.5", c.overdue && "text-red-700 dark:text-red-400")}>
              <span className="h-2.5 w-2.5 rounded-full bg-red-500" />
              Overdue <span className="font-medium tabular-nums">{c.overdue}</span>
            </span>
            {c.cancelled > 0 && (
              <span className="text-muted-foreground">Cancelled <span className="font-medium tabular-nums">{c.cancelled}</span></span>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

/**
 * The IQAC's annual work plan: activities, owners, due dates and progress. With `scope`, one
 * department's activities in it, inside its department page.
 */
export function PlanClient({
  initialPlan = null,
  initialActivity = null,
  scope,
}: { initialPlan?: string | null; initialActivity?: string | null; scope?: DepartmentScope } = {}) {
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const [chosenPlan, setChosenPlan] = useState<string | null>(initialPlan)
  const [status, setStatus] = useState<ActivityStatus | undefined>()
  const [pickedDepartment, setDepartmentId] = useState(ALL)
  const departmentId = scope?.departmentId ?? pickedDepartment
  const [mine, setMine] = useState(false)
  const [overdue, setOverdue] = useState(false)
  const [adding, setAdding] = useState(false)
  const [openActivity, setOpenActivity] = useState<string | null>(initialActivity)

  const { data: plans = [], isLoading: loadingPlans, error } = useQuery({ queryKey: iqacKeys.plans, queryFn: iqacApi.plans })
  const planId = chosenPlan ?? plans.find((p) => p.status === "APPROVED")?.id ?? plans[0]?.id
  const filters: PlanFilters = { status, department_id: departmentId === ALL ? undefined : departmentId, mine, overdue }
  const { data: plan } = useQuery({
    queryKey: iqacKeys.plan(planId ?? "", filters),
    queryFn: () => iqacApi.plan(planId!, filters),
    enabled: !!planId,
  })
  // A department's progress counts all its activities, whatever the filters.
  const ownFilters: PlanFilters = { department_id: scope?.departmentId }
  const { data: own } = useQuery({
    queryKey: iqacKeys.plan(planId ?? "", ownFilters),
    queryFn: () => iqacApi.plan(planId!, ownFilters),
    enabled: !!planId && !!scope,
  })

  const refresh = () => qc.invalidateQueries({ queryKey: iqacKeys.all })
  const approve = useMutation({
    mutationFn: () => iqacApi.approvePlan(planId!),
    onSuccess: () => { toast.success("Plan approved; owners have been told"); refresh() },
  })
  const close = useMutation({
    mutationFn: () => iqacApi.closePlan(planId!),
    onSuccess: () => { toast.success("Plan closed"); refresh() },
  })
  const add = useMutation({
    mutationFn: (input: ActivityInput) => iqacApi.addActivity(planId!, input),
    onSuccess: () => { toast.success("Activity added"); setAdding(false); refresh() },
  })

  const filtered = !!status || pickedDepartment !== ALL || mine || overdue

  return (
    <div className="space-y-6">
      <SectionHeader
        scoped={!!scope}
        title="Work Plan"
        description={scope
          ? "This department's activities in the IQAC's annual plan: who does what by when, and which criteria it helps meet."
          : "The IQAC's annual plan: who does what by when, and which criteria it helps meet."}
        actions={me?.can_manage_plan && !scope ? <NewPlanDialog onCreated={setChosenPlan} /> : undefined}
      />

      {loadingPlans ? (
        <div className="h-32 animate-pulse rounded-lg bg-muted" />
      ) : error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the work plan</AlertTitle>
          <AlertDescription>{(error as Error).message}</AlertDescription>
        </Alert>
      ) : plans.length === 0 ? (
        <Card>
          <CardContent className="pt-6 text-sm text-muted-foreground">
            No work plan yet.{" "}
            {me?.can_manage_plan
              ? "Create this year's plan, then use “Plan for the gaps” to start from the criteria that need evidence."
              : "The IQAC hasn't published one."}
          </CardContent>
        </Card>
      ) : !plan ? (
        <div className="h-32 animate-pulse rounded-lg bg-muted" />
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                {plans.length > 1 ? (
                  <Select value={planId} onValueChange={(v) => v && setChosenPlan(v as string)}>
                    <SelectTrigger className="w-72"><SelectValue>{plan.title}</SelectValue></SelectTrigger>
                    <SelectContent>
                      {plans.map((p) => <SelectItem key={p.id} value={p.id}>{p.title} ({p.academic_year})</SelectItem>)}
                    </SelectContent>
                  </Select>
                ) : (
                  <h2 className="text-lg font-semibold">{plan.title}</h2>
                )}
                <PlanStatusBadge status={plan.status} />
              </div>
              <p className="text-sm text-muted-foreground">
                Academic year {plan.academic_year}
                {plan.approved_by_name && plan.approved_at
                  ? ` · approved by ${plan.approved_by_name}, ${formatDate(plan.approved_at)}`
                  : ""}
              </p>
              {plan.description && <p className="max-w-3xl text-sm text-muted-foreground">{plan.description}</p>}
            </div>
            <div className="flex flex-wrap gap-2">
              {plan.can_manage && !scope && <SuggestDialog plan={plan} />}
              {plan.can_manage && (
                <Button size="sm" variant="outline" onClick={() => setAdding(true)}><Plus /> Add activity</Button>
              )}
              {plan.can_approve && !scope && plan.status === "DRAFT" && (
                <Button size="sm" onClick={() => approve.mutate()} disabled={approve.isPending || plan.counts.total === 0}>
                  {approve.isPending ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
                  Approve plan
                </Button>
              )}
              {plan.can_approve && !scope && plan.status === "APPROVED" && (
                <Button size="sm" variant="outline" onClick={() => {
                  if (window.confirm("Close the plan? It becomes read-only.")) close.mutate()
                }} disabled={close.isPending}>
                  <Lock /> Close plan
                </Button>
              )}
            </div>
          </div>

          {plan.status === "DRAFT" && (
            <Alert>
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Draft</AlertTitle>
              <AlertDescription>
                Owners report progress once the IQAC Director approves the plan; they are notified then.
              </AlertDescription>
            </Alert>
          )}

          {scope ? (
            own && <ProgressCard counts={countsOf(own.activities)} label="Activities done" />
          ) : (
            <ProgressCard counts={plan.counts} />
          )}

          <div className="flex flex-wrap items-center gap-3">
            <Select value={status ?? ALL} onValueChange={(v) => setStatus(v === ALL || !v ? undefined : (v as ActivityStatus))}>
              <SelectTrigger className="w-44">
                <SelectValue>{status ? ACTIVITY_STATUS_META[status].label : "Any status"}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>Any status</SelectItem>
                {(Object.keys(ACTIVITY_STATUS_META) as ActivityStatus[]).map((s) => (
                  <SelectItem key={s} value={s}>{ACTIVITY_STATUS_META[s].label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            {!scope && (
              <DepartmentPicker value={departmentId} onChange={setDepartmentId} allValue={ALL} allLabel="Every department" className="w-56" />
            )}
            <Button size="sm" variant={mine ? "default" : "outline"} aria-pressed={mine} onClick={() => setMine((v) => !v)}>
              Mine
            </Button>
            <Button size="sm" variant={overdue ? "default" : "outline"} aria-pressed={overdue} onClick={() => setOverdue((v) => !v)}>
              Overdue only
            </Button>
          </div>

          <div className="rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Activity</TableHead>
                  <TableHead className="hidden md:table-cell">Owner</TableHead>
                  <TableHead>Due</TableHead>
                  <TableHead>Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {plan.activities.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={4} className="py-10 text-center text-sm text-muted-foreground">
                      {filtered ? "No activities match these filters." : "No activities yet."}
                    </TableCell>
                  </TableRow>
                ) : (
                  plan.activities.map((a) => (
                    <TableRow key={a.id} className="cursor-pointer" onClick={() => setOpenActivity(a.id)}>
                      <TableCell className="max-w-md whitespace-normal">
                        <button type="button" className="text-left font-medium hover:underline"
                          onClick={(e) => { e.stopPropagation(); setOpenActivity(a.id) }}>
                          {a.title}
                        </button>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {a.criteria.slice(0, 4).map((c) => (
                            <Badge key={c.id} variant="secondary" className="font-mono font-normal" title={c.title}>{c.code}</Badge>
                          ))}
                          {a.criteria.length > 4 && <Badge variant="secondary" className="font-normal">+{a.criteria.length - 4}</Badge>}
                          {a.evidence.length > 0 && (
                            <span className="text-xs text-muted-foreground">· {a.evidence.length} document{a.evidence.length === 1 ? "" : "s"}</span>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="hidden md:table-cell text-sm">
                        {a.owner_name ?? <span className="text-amber-700 dark:text-amber-400">Unassigned</span>}
                        <p className="text-xs text-muted-foreground">{a.department_name ?? "Institution-wide"}</p>
                      </TableCell>
                      <TableCell className={cn("text-sm whitespace-nowrap", a.overdue && "font-medium text-red-700 dark:text-red-400")}>
                        {formatDate(a.due_date)}
                      </TableCell>
                      <TableCell><ActivityStatusBadge status={a.status} overdue={a.overdue} /></TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>

          {adding && (
            <ActivityFormDialog
              open={adding}
              onOpenChange={setAdding}
              defaultDueDate={yearEnd(plan.academic_year)}
              defaultDepartmentId={scope?.departmentId}
              saving={add.isPending}
              onSave={(input) => add.mutate(input)}
            />
          )}
          <ActivitySheet activityId={openActivity} planStatus={plan.status} onClose={() => setOpenActivity(null)} />
        </>
      )}
    </div>
  )
}
