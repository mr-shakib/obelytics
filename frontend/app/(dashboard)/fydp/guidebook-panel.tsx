"use client"

import { useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { Loader2 } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"

import {
  type ApplyOutcomesReport, CHECKPOINT_LABEL, type CompileReport, OUTCOME_LABEL, type Policy, fydpApi,
} from "./api"

export function GuidebookPanel({ policy, canManage }: { policy: Policy; canManage: boolean }) {
  const r = policy.rules
  const pass = Object.fromEntries(policy.phases.map((p) => [p.code, p]))
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{policy.title}</CardTitle>
          <CardDescription>
            FYDP Guidebook version {policy.version}
            {policy.effective_date ? `, effective ${new Date(policy.effective_date).toLocaleDateString()}` : ""}.
            Supervisor and examiner carry equal weight; each splits their marks across the phase&apos;s COs as below.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 text-sm sm:grid-cols-3">
          <Fact label="To move to the next phase" value={`at least ${r.pass_threshold_pct}% of the phase`} />
          <Fact label="Plagiarism (final report)" value={`under ${r.plagiarism_max_pct}%`} />
          <Fact label="AI-related content" value={`under ${r.ai_content_max_pct}%`} />
        </CardContent>
      </Card>

      {r.phases.map((p) => (
        <Card key={p.code}>
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <CardTitle className="text-base">{p.name} <span className="font-normal text-muted-foreground">· {p.level_term}</span></CardTitle>
              <span className="text-sm text-muted-foreground">
                Supervisor {p.supervisor_marks} + {p.examiner_kind === "EXTERNAL" ? "External examiner" : "Internal evaluator"} {p.examiner_marks} = {pass[p.code]?.total_marks} · pass {pass[p.code]?.pass_mark}
              </span>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>CO</TableHead>
                    <TableHead>PO</TableHead>
                    <TableHead>Learning domain</TableHead>
                    <TableHead>K</TableHead>
                    <TableHead>EP</TableHead>
                    <TableHead>EA</TableHead>
                    <TableHead>Assessed by</TableHead>
                    <TableHead className="text-right">Marks / evaluator</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {p.cos.map((c) => (
                    <TableRow key={c.co}>
                      <TableCell className="font-medium">{c.co}</TableCell>
                      <TableCell>{c.po}</TableCell>
                      <TableCell>{c.domain}</TableCell>
                      <TableCell>{c.knowledge.join(", ") || "–"}</TableCell>
                      <TableCell className="max-w-40 text-xs">{c.complex_problems_note ?? (c.complex_problems.join(", ") || "–")}</TableCell>
                      <TableCell>{c.complex_activities.length ? `${c.complex_activities[0]}–${c.complex_activities.at(-1)}` : "–"}</TableCell>
                      <TableCell className="text-xs">{c.assessment_tool}</TableCell>
                      <TableCell className="text-right tabular-nums">{c.marks}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <div className="grid gap-4 text-sm md:grid-cols-2">
              <div>
                <p className="mb-1 font-medium">Deliverables</p>
                <ul className="space-y-1">
                  {p.deliverables.map((d) => (
                    <li key={d.code}>
                      {d.name} <span className="text-xs text-muted-foreground">· needed for {CHECKPOINT_LABEL[d.due]}</span>
                      {d.items.length > 0 && (
                        <ul className="ml-4 list-disc text-xs text-muted-foreground">
                          {d.items.map((i) => <li key={i}>{i}</li>)}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="mb-1 font-medium">
                  Supervision{" "}
                  <span className="font-normal text-muted-foreground">
                    {p.min_meetings > 0
                      ? `· ${p.min_meetings}${p.max_meetings && p.max_meetings !== p.min_meetings ? `–${p.max_meetings}` : ""} follow-ups`
                      : "· structured reviews"}
                  </span>
                </p>
                <ul className="ml-4 list-disc text-muted-foreground">
                  {p.monitoring_checklist.map((i) => <li key={i}>{i}</li>)}
                </ul>
              </div>
            </div>
          </CardContent>
        </Card>
      ))}

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">Checkpoints</CardTitle></CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Checkpoint</TableHead>
                  <TableHead>Needs</TableHead>
                  <TableHead>If not passed</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {r.checkpoints.map((c) => (
                  <TableRow key={c.code}>
                    <TableCell>{c.name}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {[
                        c.requires_supervisor_recommendation && "supervisor recommendation",
                        c.requires_board && "board",
                        c.marks_bearing && `${r.pass_threshold_pct}% marks`,
                        c.code === "PRE_DEFENSE" && "readiness check",
                      ].filter(Boolean).join(", ") || "approval form"}
                    </TableCell>
                    <TableCell><Badge variant="outline">{OUTCOME_LABEL[c.on_fail]}</Badge></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">Pre-Defense readiness</CardTitle></CardHeader>
          <CardContent>
            <ul className="ml-4 list-disc space-y-1 text-sm">
              {r.readiness_checklist.map((i) => <li key={i}>{i}</li>)}
              <li>Plagiarism under {r.plagiarism_max_pct}%, AI-related content under {r.ai_content_max_pct}%</li>
            </ul>
          </CardContent>
        </Card>
      </div>

      {canManage && <ObeActions />}
    </div>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  )
}

function ObeActions() {
  const { data: courses = [] } = useQuery({ queryKey: ["fydp", "lookup", "courses"], queryFn: fydpApi.courses })
  const { data: offerings = [] } = useQuery({ queryKey: ["fydp", "lookup", "offerings"], queryFn: () => fydpApi.offerings() })
  const [courseKey, setCourseKey] = useState<string | null>(null)
  const [offeringId, setOfferingId] = useState<string | null>(null)
  const [applied, setApplied] = useState<ApplyOutcomesReport | null>(null)
  const [compiled, setCompiled] = useState<CompileReport | null>(null)
  const course = courses.find((c) => `${c.curriculum_id}:${c.course_id}` === courseKey)

  const apply = useMutation({
    mutationFn: () => fydpApi.applyOutcomes(course!.curriculum_id, course!.course_id),
    onSuccess: (report) => {
      setApplied(report)
      toast.success(`${report.cos_created.length} COs created, ${report.po_mappings} CO–PO links added`)
    },
  })
  const compile = useMutation({
    mutationFn: () => fydpApi.compile(offeringId as string),
    onSuccess: (report) => {
      setCompiled(report)
      toast.success(`${report.students_compiled} students compiled: ${report.marksheet_columns_written} marksheet columns over ${report.assessments_written} COs`)
    },
  })

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">1 · Put the guidebook COs on the FYDP course</CardTitle>
          <CardDescription>
            Creates CO1–CO12 where missing and maps each to its PO, learning-domain levels, K, EP1 and EA.
            New COs get a placeholder statement: replace it with the wording from the course outline.
            A CO the course already maps to POs keeps its mapping.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <Select value={courseKey ?? ""} onValueChange={(v) => setCourseKey((v as string) || null)}>
            <SelectTrigger className="w-full" disabled={courses.length === 0}>
              <SelectValue placeholder={courses.length ? "Select the FYDP course" : "No thesis/defense course found"}>
                {() => (course ? `${course.course_code} ${course.course_title} — ${course.curriculum_name}` : courses.length ? "Select the FYDP course" : "No thesis/defense course found")}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              {courses.map((c) => (
                <SelectItem key={`${c.curriculum_id}:${c.course_id}`} value={`${c.curriculum_id}:${c.course_id}`}>
                  {c.course_code} {c.course_title} — {c.curriculum_name} ({c.co_count} COs)
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button size="sm" disabled={!course || apply.isPending} onClick={() => apply.mutate()}>
            {apply.isPending && <Loader2 className="animate-spin" />} Apply guidebook outcomes
          </Button>
          {applied && (
            <div className="space-y-1 rounded-md border p-3 text-xs">
              <p>Created: {applied.cos_created.join(", ") || "none"} · already there: {applied.cos_existing.join(", ") || "none"}</p>
              <p>
                Links added: {applied.po_mappings} PO, {applied.bloom_levels} domain level, {applied.knowledge_profiles} K,{" "}
                {applied.complex_problems} EP, {applied.complex_activities} EA
              </p>
              {applied.missing_reference.length > 0 && (
                <p className="text-amber-700 dark:text-amber-400">
                  Not found in reference data (add them, then apply again): {applied.missing_reference.join(", ")}
                </p>
              )}
              {applied.po_kept.length > 0 && (
                <div className="text-amber-700 dark:text-amber-400">
                  <p>Different from the guidebook (check with the course outline):</p>
                  <ul className="list-disc pl-4">
                    {applied.po_kept.map((m) => <li key={m}>{m}</li>)}
                  </ul>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">2 · Compile decided marks into a course offering</CardTitle>
          <CardDescription>
            Writes each student&apos;s own decided marks into the offering&apos;s marksheet, one column per CO and evaluator.
            The results then go through the usual submit → approve → publish workflow; once published, every student
            sees their own CO and PO attainment for the course in My Results.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <Select value={offeringId ?? ""} onValueChange={(v) => setOfferingId((v as string) || null)}>
            <SelectTrigger className="w-full" disabled={offerings.length === 0}>
              <SelectValue placeholder={offerings.length ? "Select the FYDP offering" : "No thesis/defense offering found"}>
                {(v: string) => (v ? offerings.find((o) => o.id === v)?.label : null) ?? (offerings.length ? "Select the FYDP offering" : "No thesis/defense offering found")}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              {offerings.map((o) => (
                <SelectItem key={o.id} value={o.id}>
                  {o.label} · {o.enrolled} enrolled{o.result_status && o.result_status !== "DRAFT" ? ` · results ${o.result_status.toLowerCase()}` : ""}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button size="sm" disabled={!offeringId || compile.isPending} onClick={() => compile.mutate()}>
            {compile.isPending && <Loader2 className="animate-spin" />} Compile marks
          </Button>
          {compiled && (
            <div className="space-y-1 rounded-md border p-3 text-xs">
              <p>{compiled.students_compiled} students · {compiled.marksheet_columns_written} marksheet columns over {compiled.assessments_written} COs written.</p>
              {compiled.members_not_enrolled.length > 0 && (
                <p className="text-amber-700 dark:text-amber-400">
                  Group members not enrolled in this offering (not compiled):{" "}
                  {compiled.members_not_enrolled.map((s) => s.student_id_number).join(", ")}
                </p>
              )}
              {compiled.enrolled_without_fydp_marks.length > 0 && (
                <p className="text-amber-700 dark:text-amber-400">
                  Enrolled but with no decided FYDP marks here:{" "}
                  {compiled.enrolled_without_fydp_marks.map((s) => s.student_id_number).join(", ")}
                </p>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
