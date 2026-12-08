"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import QRCode from "qrcode"
import {
  AlertCircle, ArrowDown, ArrowLeft, ArrowUp, Copy, Download, FileUp, Loader2, Lock, Plus, Printer, Send,
  Trash2, TrendingDown,
} from "lucide-react"
import { toast } from "sonner"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { SurveyStatusBadge, formatDate } from "@/components/iqac/badges"
import { CqiItemFormDialog } from "@/components/iqac/cqi-item-form"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import {
  AUDIENCE_LABELS, RATING_SCALE, iqacApi, surveyLink, type CqiItemInput, type QuestionInput, type QuestionKind,
  type QuestionResult, type SurveyDetail,
} from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const KIND_LABELS: Record<QuestionKind, string> = {
  RATING: "Rating (agree / disagree, 1-5)",
  CHOICE: "One choice",
  TEXT: "Written answer",
}

// Diverging: disagree (red) – neutral (gray) – agree (blue).
const LIKERT = [
  "bg-red-600 dark:bg-red-500",
  "bg-red-300 dark:bg-red-800",
  "bg-zinc-300 dark:bg-zinc-600",
  "bg-sky-300 dark:bg-sky-800",
  "bg-sky-600 dark:bg-sky-500",
]
const LOW_MEAN = 3.5

function QuestionsEditor({ survey, onSaved }: { survey: SurveyDetail; onSaved: (s: SurveyDetail) => void }) {
  const [questions, setQuestions] = useState<QuestionInput[]>(
    survey.questions.map(({ text, kind, options, required }) => ({ text, kind, options, required })),
  )
  const [dirty, setDirty] = useState(false)
  const save = useMutation({
    mutationFn: () => iqacApi.updateSurvey(survey.id, {
      questions: questions.map((q) => ({ ...q, options: q.kind === "CHOICE" ? q.options.filter((o) => o.trim()) : [] })),
    }),
    onSuccess: (s) => { toast.success("Questions saved"); setDirty(false); onSaved(s) },
  })
  const change = (i: number, patch: Partial<QuestionInput>) => {
    setQuestions((qs) => qs.map((q, n) => (n === i ? { ...q, ...patch } : q)))
    setDirty(true)
  }
  const move = (i: number, by: number) => {
    setQuestions((qs) => {
      const next = [...qs]
      const [q] = next.splice(i, 1)
      next.splice(i + by, 0, q)
      return next
    })
    setDirty(true)
  }
  return (
    <div className="space-y-3">
      <ol className="space-y-3">
        {questions.map((q, i) => (
          <li key={i} className="space-y-2 rounded-lg border p-3">
            <div className="flex items-start gap-2">
              <span className="w-6 pt-2 text-sm tabular-nums text-muted-foreground">{i + 1}.</span>
              <Input value={q.text} maxLength={500} onChange={(e) => change(i, { text: e.target.value })}
                placeholder={q.kind === "RATING" ? "A statement, e.g. Teachers explain the material clearly." : "A question"} />
              <div className="flex shrink-0">
                <Button size="icon" variant="ghost" aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                <Button size="icon" variant="ghost" aria-label="Move down" disabled={i === questions.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
                <Button size="icon" variant="ghost" aria-label="Remove" onClick={() => { setQuestions((qs) => qs.filter((_, n) => n !== i)); setDirty(true) }}><Trash2 /></Button>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3 pl-8">
              <Select value={q.kind} onValueChange={(v) => v && change(i, { kind: v as QuestionKind })}>
                <SelectTrigger className="w-64"><SelectValue>{KIND_LABELS[q.kind]}</SelectValue></SelectTrigger>
                <SelectContent>
                  {(Object.keys(KIND_LABELS) as QuestionKind[]).map((k) => <SelectItem key={k} value={k}>{KIND_LABELS[k]}</SelectItem>)}
                </SelectContent>
              </Select>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-primary" checked={q.required}
                  onChange={(e) => change(i, { required: e.target.checked })} />
                Required
              </label>
            </div>
            {q.kind === "CHOICE" && (
              <div className="pl-8">
                <Textarea rows={3} value={q.options.join("\n")}
                  onChange={(e) => change(i, { options: e.target.value.split("\n") })}
                  placeholder={"One option per line\nYes\nNo"} />
              </div>
            )}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={() => {
          setQuestions((qs) => [...qs, { text: "", kind: "RATING", options: [], required: true }])
          setDirty(true)
        }}>
          <Plus /> Add question
        </Button>
        <Button size="sm" onClick={() => save.mutate()} disabled={!dirty || save.isPending || questions.some((q) => !q.text.trim())}>
          {save.isPending && <Loader2 className="animate-spin" />}
          Save questions
        </Button>
        {dirty && <span className="self-center text-xs text-muted-foreground">Unsaved changes</span>}
      </div>
    </div>
  )
}

function QuestionsList({ survey }: { survey: SurveyDetail }) {
  return (
    <ol className="space-y-2">
      {survey.questions.map((q, i) => (
        <li key={q.id} className="flex gap-3 text-sm">
          <span className="w-6 tabular-nums text-muted-foreground">{i + 1}.</span>
          <span>
            {q.text}{q.required ? "" : <span className="text-muted-foreground"> (optional)</span>}
            <span className="block text-xs text-muted-foreground">
              {KIND_LABELS[q.kind]}{q.kind === "CHOICE" ? `: ${q.options.join(", ")}` : ""}
            </span>
          </span>
        </li>
      ))}
    </ol>
  )
}

function SharePanel({ survey }: { survey: SurveyDetail }) {
  const link = surveyLink(survey.public_token)
  const [qr, setQr] = useState<string | null>(null)
  useEffect(() => {
    QRCode.toDataURL(link, { width: 640, margin: 2, errorCorrectionLevel: "M" }).then(setQr)
  }, [link])

  function printPoster() {
    if (!qr) return
    const win = window.open("", "_blank", "width=800,height=1000")
    if (!win) return
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!)
    win.document.write(`<!doctype html><html><head><title>${esc(survey.title)}</title>
      <style>body{font-family:system-ui,sans-serif;text-align:center;padding:48px;color:#111}
      h1{font-size:34px;margin:0 0 8px}p{font-size:18px;color:#444;margin:4px 0}img{width:420px;height:420px;margin:28px auto}
      .url{font-family:monospace;font-size:14px;word-break:break-all}</style></head><body>
      <h1>${esc(survey.title)}</h1>
      <p>${esc(AUDIENCE_LABELS[survey.audience])}: your feedback helps us improve.</p>
      <img src="${qr}" alt="QR code" />
      <p><strong>Scan with your phone camera.</strong> Anonymous; takes about 3 minutes.</p>
      <p class="url">${esc(link)}</p>
      ${survey.closes_on ? `<p>Open until ${esc(formatDate(survey.closes_on))}</p>` : ""}
      <script>window.onload=()=>{window.print()}</script></body></html>`)
    win.document.close()
  }

  return (
    <div className="grid gap-6 md:grid-cols-[18rem_minmax(0,1fr)]">
      <div className="rounded-xl border bg-white p-3">
        {/* eslint-disable-next-line @next/next/no-img-element -- a generated data URL */}
        {qr ? <img src={qr} alt={`QR code for ${survey.title}`} className="h-auto w-full" /> : <div className="aspect-square animate-pulse rounded bg-muted" />}
      </div>
      <div className="space-y-4">
        <div className="space-y-1.5">
          <p className="text-sm font-medium">Survey link</p>
          <div className="flex gap-2">
            <Input readOnly value={link} className="font-mono text-xs" onFocus={(e) => e.target.select()} />
            <Button variant="outline" onClick={() => { navigator.clipboard.writeText(link); toast.success("Link copied") }}>
              <Copy /> Copy
            </Button>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" disabled={!qr} onClick={() => {
            const a = document.createElement("a")
            a.href = qr!
            a.download = `${survey.title.replace(/[^\w-]+/g, "-").toLowerCase()}-qr.png`
            a.click()
          }}>
            <Download /> QR code (PNG)
          </Button>
          <Button variant="outline" disabled={!qr} onClick={printPoster}><Printer /> Print a poster</Button>
        </div>
        <p className="text-sm text-muted-foreground">
          Anyone with the link can answer, without logging in. Answers are anonymous: no name, email or IP address is kept,
          and each phone or browser can answer once.
          {survey.status !== "OPEN" && " The survey isn't taking responses now."}
        </p>
      </div>
    </div>
  )
}

function RatingBar({ q }: { q: QuestionResult }) {
  const total = q.distribution.reduce((a, b) => a + b, 0)
  if (!total) return <p className="text-xs text-muted-foreground">No answers yet.</p>
  return (
    <div className="flex h-3 w-full gap-0.5 overflow-hidden rounded-full">
      {q.distribution.map((n, i) => n ? (
        <div key={i} className={cn("h-full first:rounded-l-full last:rounded-r-full", LIKERT[i])}
          style={{ width: `${(100 * n) / total}%` }}
          title={`${RATING_SCALE[i]}: ${n} (${Math.round((100 * n) / total)}%)`} />
      ) : null)}
    </div>
  )
}

function ResultsPanel({ survey, canRaise }: { survey: SurveyDetail; canRaise: boolean }) {
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({ queryKey: iqacKeys.surveyResults(survey.id), queryFn: () => iqacApi.surveyResults(survey.id) })
  const [raising, setRaising] = useState<QuestionResult | null>(null)
  const raise = useMutation({
    mutationFn: (input: CqiItemInput) => iqacApi.raiseCqi(input),
    onSuccess: (item) => { toast.success(`${item.ref} added to the CQI register`); setRaising(null); qc.invalidateQueries({ queryKey: iqacKeys.all }) },
  })
  if (isLoading || !data) return <div className="h-40 animate-pulse rounded-lg bg-muted" />
  if (!data.survey.responses) {
    return <p className="text-sm text-muted-foreground">No responses yet. Share the link or QR code to start collecting them.</p>
  }
  const hasRatings = data.questions.some((q) => q.kind === "RATING")
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex gap-8">
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Responses</p>
            <p className="text-3xl font-semibold tabular-nums">{data.survey.responses}</p>
          </div>
          {data.survey.mean_rating != null && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Mean rating</p>
              <p className="text-3xl font-semibold tabular-nums">{data.survey.mean_rating.toFixed(2)} <span className="text-base font-normal text-muted-foreground">of 5</span></p>
            </div>
          )}
        </div>
        {hasRatings && (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Rating scale">
            {RATING_SCALE.map((label, i) => (
              <li key={label} className="flex items-center gap-1.5"><span className={cn("h-2.5 w-2.5 rounded-sm", LIKERT[i])} />{i + 1} {label}</li>
            ))}
          </ul>
        )}
      </div>
      <ol className="divide-y rounded-lg border">
        {data.questions.map((q, i) => (
          <li key={q.id} className="space-y-2 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <p className="text-sm font-medium"><span className="mr-2 tabular-nums text-muted-foreground">{i + 1}.</span>{q.text}</p>
              <span className="text-xs text-muted-foreground">{q.answered} answered</span>
            </div>
            {q.kind === "RATING" && (
              <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4">
                <RatingBar q={q} />
                <span className={cn("w-20 text-right text-sm font-medium tabular-nums", q.mean != null && q.mean < LOW_MEAN && "text-red-700 dark:text-red-400")}>
                  {q.mean != null ? `${q.mean.toFixed(2)} / 5` : "–"}
                </span>
              </div>
            )}
            {q.kind === "RATING" && canRaise && q.mean != null && q.mean < LOW_MEAN && (
              <Button size="sm" variant="outline" onClick={() => setRaising(q)}>
                <TrendingDown /> Raise a CQI item
              </Button>
            )}
            {q.kind === "CHOICE" && (
              <ul className="space-y-1.5">
                {q.options.map((option, n) => {
                  const count = q.distribution[n] ?? 0
                  const pct = q.answered ? (100 * count) / q.answered : 0
                  return (
                    <li key={option} className="grid grid-cols-[10rem_minmax(0,1fr)_4.5rem] items-center gap-3 text-sm" title={`${option}: ${count}`}>
                      <span className="truncate">{option}</span>
                      <span className="h-2 rounded-full bg-muted">
                        <span className="block h-full rounded-full bg-sky-600 dark:bg-sky-400" style={{ width: `${pct}%` }} />
                      </span>
                      <span className="text-right tabular-nums text-muted-foreground">{count} · {Math.round(pct)}%</span>
                    </li>
                  )
                })}
              </ul>
            )}
            {q.kind === "TEXT" && (
              q.comments.length === 0 ? <p className="text-xs text-muted-foreground">No comments.</p> : (
                <ul className="max-h-64 space-y-1.5 overflow-y-auto text-sm">
                  {q.comments.map((c, n) => <li key={n} className="rounded-md bg-muted/50 px-3 py-2">{c}</li>)}
                </ul>
              )
            )}
          </li>
        ))}
      </ol>
      {raising && (
        <CqiItemFormDialog
          open
          onOpenChange={(v) => { if (!v) setRaising(null) }}
          preset={{
            source: "SURVEY",
            title: `Low rating: ${raising.text.replace(/\.$/, "")}`.slice(0, 300),
            description: `${survey.title}: mean ${raising.mean?.toFixed(2)} of 5 from ${raising.answered} ${AUDIENCE_LABELS[survey.audience].toLowerCase()}.`,
          }}
          saving={raise.isPending}
          onSave={(input) => raise.mutate(input)}
        />
      )}
    </div>
  )
}

/** One survey: its questions, the link and QR code, and the results. */
export function SurveyDetailClient({ id }: { id: string }) {
  const router = useRouter()
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const { data: survey, isLoading, error } = useQuery({ queryKey: iqacKeys.survey(id), queryFn: () => iqacApi.survey(id) })
  const refresh = (s?: SurveyDetail) => {
    if (s) qc.setQueryData(iqacKeys.survey(s.id), s)
    qc.invalidateQueries({ queryKey: iqacKeys.all })
  }
  const open = useMutation({ mutationFn: () => iqacApi.openSurvey(id), onSuccess: (s) => { toast.success("Survey open: share the link or QR code"); refresh(s) } })
  const close = useMutation({ mutationFn: () => iqacApi.closeSurvey(id), onSuccess: (s) => { toast.success("Survey closed"); refresh(s) } })
  const remove = useMutation({
    mutationFn: () => iqacApi.deleteSurvey(id),
    onSuccess: () => { toast.success("Draft deleted"); qc.invalidateQueries({ queryKey: iqacKeys.surveys }); router.push("/iqac/surveys") },
  })
  const file = useMutation({
    mutationFn: async () => {
      const frameworks = await iqacApi.frameworks()
      const bac = frameworks.find((f) => f.code === "BAC")
      const detail = bac ? await iqacApi.framework(bac.id) : null
      const criterion = detail?.standard_list.flatMap((s) => s.criteria).find((c) => c.code === "10-2")
      return iqacApi.fileSurveyResults(id, criterion ? [criterion.id] : [])
    },
    onSuccess: () => { toast.success("Results filed in the evidence vault for review"); refresh() },
  })

  if (isLoading) return <div className="h-64 animate-pulse rounded-lg bg-muted" />
  if (error || !survey) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>Couldn&apos;t load the survey</AlertTitle>
        <AlertDescription>{(error as Error | null)?.message ?? "Not found"}</AlertDescription>
      </Alert>
    )
  }
  const manage = survey.can_manage

  return (
    <div className="space-y-6">
      <Link href="/iqac/surveys" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" /> Surveys
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">{survey.title}</h1>
            <SurveyStatusBadge status={survey.status} />
          </div>
          <p className="text-sm text-muted-foreground">
            {AUDIENCE_LABELS[survey.audience]} · {survey.academic_year}
            {survey.department_name ? ` · ${survey.department_name}` : ""}
            {survey.closes_on ? ` · closes ${formatDate(survey.closes_on)}` : ""}
          </p>
          {survey.results_document_id && (
            <p className="text-sm">
              <Link href={`/iqac/evidence/${survey.results_document_id}`} className="underline-offset-4 hover:underline">Results filed in the evidence vault</Link>
            </p>
          )}
        </div>
        {manage && (
          <div className="flex flex-wrap gap-2">
            {survey.status === "DRAFT" && (
              <>
                <Button size="sm" variant="ghost" onClick={() => { if (window.confirm("Delete this draft?")) remove.mutate() }} disabled={remove.isPending}>
                  <Trash2 /> Delete
                </Button>
                <Button size="sm" onClick={() => open.mutate()} disabled={open.isPending || survey.questions.length === 0}>
                  {open.isPending ? <Loader2 className="animate-spin" /> : <Send />} Open survey
                </Button>
              </>
            )}
            {survey.status !== "DRAFT" && survey.responses > 0 && !!me?.can_upload && (
              <Button size="sm" variant="outline" onClick={() => file.mutate()} disabled={file.isPending}
                title="Generate a PDF of the results and file it in the evidence vault (BAC 10-2)">
                {file.isPending ? <Loader2 className="animate-spin" /> : <FileUp />} File results in vault
              </Button>
            )}
            {survey.status === "OPEN" && (
              <Button size="sm" variant="outline" onClick={() => { if (window.confirm("Close the survey? Its link stops taking answers.")) close.mutate() }} disabled={close.isPending}>
                <Lock /> Close survey
              </Button>
            )}
          </div>
        )}
      </div>
      {survey.description && <p className="max-w-3xl text-sm text-muted-foreground">{survey.description}</p>}

      <Tabs defaultValue={survey.status === "DRAFT" ? "questions" : "results"}>
        <TabsList>
          {survey.status !== "DRAFT" && <TabsTrigger value="results">Results</TabsTrigger>}
          {survey.status !== "DRAFT" && manage && <TabsTrigger value="share">Link and QR code</TabsTrigger>}
          <TabsTrigger value="questions">Questions ({survey.questions.length})</TabsTrigger>
        </TabsList>
        <TabsContent value="results" className="pt-4">
          <ResultsPanel survey={survey} canRaise={!!me?.can_manage_cqi} />
        </TabsContent>
        <TabsContent value="share" className="pt-4">
          <SharePanel survey={survey} />
        </TabsContent>
        <TabsContent value="questions" className="pt-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Questions</CardTitle>
              {survey.status === "DRAFT" && manage && (
                <p className="text-xs text-muted-foreground">Rating questions are statements answered from 1 (strongly disagree) to 5 (strongly agree). Questions are fixed once the survey opens.</p>
              )}
            </CardHeader>
            <CardContent>
              {survey.status === "DRAFT" && manage
                ? <QuestionsEditor key={survey.questions.map((q) => q.id).join()} survey={survey} onSaved={refresh} />
                : <QuestionsList survey={survey} />}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
