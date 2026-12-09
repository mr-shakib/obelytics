"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, Loader2, MessageSquareText, Plus } from "lucide-react"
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
import { Textarea } from "@/components/ui/textarea"
import { SurveyStatusBadge } from "@/components/iqac/badges"
import { SectionHeader, type DepartmentScope } from "@/components/iqac/structure"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import { AUDIENCE_LABELS, iqacApi, type SurveyAudience, type SurveySummary } from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const NONE = "__none__"
const BLANK = "__blank__"

function academicYearNow() {
  const now = new Date()
  const start = now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1
  return `${start}-${start + 1}`
}

function NewSurveyDialog({ defaultDepartmentId }: { defaultDepartmentId?: string }) {
  const router = useRouter()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const { data: templates = [] } = useQuery({ queryKey: iqacKeys.surveyTemplates, queryFn: iqacApi.surveyTemplates, enabled: open })
  const [template, setTemplate] = useState<string>("student")
  const [title, setTitle] = useState("")
  const [audience, setAudience] = useState<SurveyAudience>("STUDENT")
  const [year, setYear] = useState(academicYearNow)
  const [departmentId, setDepartmentId] = useState(defaultDepartmentId ?? NONE)
  const [closesOn, setClosesOn] = useState("")
  const [description, setDescription] = useState("")

  const chosen = templates.find((t) => t.key === template)
  const create = useMutation({
    mutationFn: () => iqacApi.createSurvey({
      title: (title.trim() || chosen?.title || "Survey"),
      description: description.trim() || chosen?.description || null,
      audience,
      academic_year: year.trim(),
      department_id: departmentId === NONE ? null : departmentId,
      closes_on: closesOn || null,
      template: template === BLANK ? null : template,
    }),
    onSuccess: (s) => {
      toast.success("Survey created as a draft")
      qc.invalidateQueries({ queryKey: iqacKeys.surveys })
      router.push(`/iqac/surveys/${s.id}`)
    },
  })

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" />}>
        <Plus /> New survey
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>New survey</DialogTitle>
          <DialogDescription>
            Start from a question set and adjust it. Respondents answer anonymously through a link or QR code; no login, no names.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label>Start from</Label>
            <div className="grid gap-2 sm:grid-cols-2">
              {templates.map((t) => (
                <button key={t.key} type="button"
                  onClick={() => { setTemplate(t.key); setAudience(t.audience); setTitle("") }}
                  className={cn("rounded-lg border p-3 text-left text-sm transition-colors hover:bg-muted/50",
                    template === t.key && "border-primary ring-1 ring-primary")}>
                  <span className="font-medium">{t.title}</span>
                  <span className="block text-xs text-muted-foreground">{t.questions.length} questions · {AUDIENCE_LABELS[t.audience]}</span>
                </button>
              ))}
              <button type="button" onClick={() => { setTemplate(BLANK); setTitle("") }}
                className={cn("rounded-lg border border-dashed p-3 text-left text-sm hover:bg-muted/50",
                  template === BLANK && "border-primary ring-1 ring-primary")}>
                <span className="font-medium">Blank survey</span>
                <span className="block text-xs text-muted-foreground">Write your own questions</span>
              </button>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="sv-title">Title</Label>
            <Input id="sv-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)}
              placeholder={chosen ? `${chosen.title} ${year}` : "e.g. Library user survey"} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Who answers</Label>
              <Select value={audience} onValueChange={(v) => v && setAudience(v as SurveyAudience)}>
                <SelectTrigger className="w-full"><SelectValue>{AUDIENCE_LABELS[audience]}</SelectValue></SelectTrigger>
                <SelectContent>
                  {(Object.keys(AUDIENCE_LABELS) as SurveyAudience[]).map((a) => (
                    <SelectItem key={a} value={a}>{AUDIENCE_LABELS[a]}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sv-year">Academic year</Label>
              <Input id="sv-year" value={year} onChange={(e) => setYear(e.target.value)} placeholder="2026-2027" />
            </div>
            <div className="space-y-1.5">
              <Label>Department</Label>
              <DepartmentPicker value={departmentId} onChange={setDepartmentId} allValue={NONE} allLabel="Institution-wide" className="w-full" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sv-close">Closes on <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input id="sv-close" type="date" value={closesOn} onChange={(e) => setClosesOn(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="sv-desc">Introduction shown to respondents <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea id="sv-desc" rows={2} value={description} onChange={(e) => setDescription(e.target.value)}
              placeholder={chosen?.description} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={() => create.mutate()} disabled={create.isPending || !/^\d{4}-\d{2,4}$/.test(year.trim())}>
            {create.isPending && <Loader2 className="animate-spin" />}
            Create draft
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function SurveyRow({ s }: { s: SurveySummary }) {
  return (
    <li>
      <Link href={`/iqac/surveys/${s.id}`} className="flex flex-wrap items-center gap-x-6 gap-y-2 p-4 hover:bg-muted/50">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{s.title}</p>
          <p className="text-sm text-muted-foreground">
            {AUDIENCE_LABELS[s.audience]} · {s.academic_year}{s.department_name ? ` · ${s.department_name}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-5 text-sm">
          <span className="tabular-nums"><span className="font-medium">{s.responses}</span> <span className="text-muted-foreground">responses</span></span>
          <span className="w-24 tabular-nums text-muted-foreground" title="Mean of the rating questions, 1 to 5">
            {s.mean_rating != null ? <><span className="font-medium text-foreground">{s.mean_rating.toFixed(2)}</span> of 5</> : "No ratings"}
          </span>
          <SurveyStatusBadge status={s.status} />
          {s.results_document_id && <Badge variant="outline" className="font-normal">Filed</Badge>}
        </div>
      </Link>
    </li>
  )
}

/**
 * Stakeholder surveys: students, alumni, employers and faculty, answered anonymously. With
 * `scope`, one department's surveys, inside its department page.
 */
export function SurveysClient({ scope }: { scope?: DepartmentScope } = {}) {
  const { data: me } = useIqacMe()
  const { data: all = [], isLoading, error } = useQuery({ queryKey: iqacKeys.surveys, queryFn: iqacApi.surveys })
  const surveys = scope ? all.filter((s) => s.department_id === scope.departmentId) : all
  return (
    <div className="space-y-6">
      <SectionHeader
        scoped={!!scope}
        title="Surveys"
        description={scope
          ? "Surveys run for this department: share a link or QR code, read the results, and act on what they show."
          : "Stakeholder feedback for BAC criterion 10-2: share a link or QR code, read the results, and act on what they show."}
        actions={me?.can_manage_surveys ? <NewSurveyDialog defaultDepartmentId={scope?.departmentId} /> : undefined}
      />
      {isLoading ? (
        <div className="h-32 animate-pulse rounded-lg bg-muted" />
      ) : error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the surveys</AlertTitle>
          <AlertDescription>{(error as Error).message}</AlertDescription>
        </Alert>
      ) : surveys.length === 0 ? (
        <Card>
          <CardContent className="flex items-center gap-3 pt-6 text-sm text-muted-foreground">
            <MessageSquareText className="h-5 w-5" />
            {scope ? "No surveys for this department yet." : "No surveys yet."}{me?.can_manage_surveys ? " Start one from the student, alumni, employer or faculty question set." : ""}
          </CardContent>
        </Card>
      ) : (
        <ul className="divide-y rounded-lg border">{surveys.map((s) => <SurveyRow key={s.id} s={s} />)}</ul>
      )}
    </div>
  )
}
