"use client"

import { useRef, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"
import { AlertCircle, CheckCircle2, Download, FileSpreadsheet, Info, Loader2, Upload } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import {
  fydpMarksApi,
  type FydpImportPreview,
  type FydpUploadScope,
} from "@/lib/api/fydp-marks"

const MAX_FILE_BYTES = 5 * 1024 * 1024
const ROWS_SHOWN = 300

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`

interface Props {
  /** Upload for every section of the course (the coordinator, on the course page). */
  courseId?: string
  /** Upload for one section only (its teacher, on the section's marksheet). */
  sectionOfferingId?: string
}

/**
 * Upload the FYDP's final marks per CO from a spreadsheet: download the template (or use the
 * other platform's export), upload it, check what will be saved, then confirm.
 */
export function FydpMarksUploadDialog({ courseId, sectionOfferingId }: Props) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [chosenTerm, setChosenTerm] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<FydpImportPreview | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [downloading, setDownloading] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const forCourse = !sectionOfferingId && !!courseId
  const { data: terms = [], isLoading: loadingTerms } = useQuery({
    queryKey: ["fydp-marks", "terms", courseId],
    queryFn: () => fydpMarksApi.terms(courseId!),
    enabled: open && forCourse,
  })
  const termId = chosenTerm ?? terms.find((t) => t.status === "ACTIVE")?.id ?? terms[0]?.id ?? null
  const scope: FydpUploadScope | null = sectionOfferingId
    ? { sectionOfferingId }
    : courseId && termId
      ? { courseId, termId }
      : null

  function clearFile() {
    setFile(null)
    setPreview(null)
    setProblem(null)
    if (inputRef.current) inputRef.current.value = ""
  }

  const check = useMutation({
    mutationFn: (f: File) => fydpMarksApi.preview(scope!, f),
    onMutate: () => {
      setPreview(null)
      setProblem(null)
    },
    onSuccess: setPreview,
    onError: (e: Error) => setProblem(e.message),
  })

  const save = useMutation({
    mutationFn: () => fydpMarksApi.importMarks(scope!, file!),
    onSuccess: (result) => {
      toast.success(
        `Saved ${plural(result.marks_saved, "mark")} for ${plural(result.students, "student")}` +
          (result.sections.length > 1 ? ` in ${result.sections.length} sections` : ""),
      )
      qc.invalidateQueries({ queryKey: ["marksheets"] })
      qc.invalidateQueries({ queryKey: ["results"] })
      setOpen(false)
      clearFile()
    },
    onError: (e: Error) => setProblem(e.message),
  })

  function pick(f: File | undefined) {
    if (!f || !scope) return
    setFile(f)
    if (!/\.(xlsx|csv)$/i.test(f.name)) {
      setPreview(null)
      setProblem("Upload an Excel workbook (.xlsx) or a CSV file. Older .xls files: save them as .xlsx first.")
      return
    }
    if (f.size > MAX_FILE_BYTES) {
      setPreview(null)
      setProblem("The file is larger than 5 MB.")
      return
    }
    check.mutate(f)
  }

  async function downloadTemplate() {
    if (!scope) return
    setDownloading(true)
    try {
      await fydpMarksApi.downloadTemplate(scope)
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setDownloading(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) clearFile() }}>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        <Upload className="h-3.5 w-3.5" />
        Upload FYDP marks
      </DialogTrigger>
      <DialogContent className="sm:max-w-5xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Upload FYDP marks</DialogTitle>
          <DialogDescription>
            The final marks from the FYDP platform: one row per student, one column per CO.{" "}
            {forCourse
              ? "Each student's marks go to their own section."
              : "Marks are saved for this section only."}{" "}
            Nothing is saved until you have checked the file and confirmed.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-5 py-1">
          {forCourse && (
            <div className="space-y-1.5">
              <Label>Semester</Label>
              {loadingTerms ? (
                <div className="h-9 w-64 animate-pulse rounded bg-muted" />
              ) : terms.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  This course has no sections yet, or none that you teach.
                </p>
              ) : (
                <Select
                  value={termId}
                  onValueChange={(v) => { if (v) { setChosenTerm(v as string); clearFile() } }}
                >
                  <SelectTrigger className="w-64">
                    <SelectValue placeholder="Choose a semester">
                      {terms.find((t) => t.id === termId)?.name}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {terms.map((t) => (
                      <SelectItem key={t.id} value={t.id}>
                        {t.name} · {plural(t.sections, "section")}
                        {t.status !== "ACTIVE" ? ` (${t.status.toLowerCase()})` : ""}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>
          )}

          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium">1. Get the template (optional)</p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Lists the students with one column per CO and the marks already saved. An export from the
                FYDP platform works too if it has a student ID column and columns named CO1, CO2…
                Write A in every CO column for a student who was absent.
              </p>
            </div>
            <Button
              variant="outline" size="sm" className="shrink-0"
              onClick={downloadTemplate} disabled={!scope || downloading}
            >
              {downloading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
              Download template
            </Button>
          </div>

          <div>
            <p className="mb-2 text-sm font-medium">2. Upload the marks file</p>
            <button
              type="button"
              disabled={!scope || check.isPending || save.isPending}
              onClick={() => inputRef.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]) }}
              className="flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-muted-foreground/25 bg-muted/20 px-6 py-7 text-center transition-colors hover:border-muted-foreground/50 hover:bg-muted/40 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {check.isPending ? (
                <Loader2 className="h-8 w-8 animate-spin text-muted-foreground/60" />
              ) : (
                <FileSpreadsheet className="h-8 w-8 text-muted-foreground/50" />
              )}
              <p className="text-sm font-medium">
                {check.isPending
                  ? "Checking the file…"
                  : file
                    ? `${file.name}: click to choose another file`
                    : "Drop the file here or click to browse"}
              </p>
              <p className="text-xs text-muted-foreground">Excel (.xlsx) or CSV, up to 5 MB</p>
            </button>
            <input
              ref={inputRef}
              type="file"
              accept=".xlsx,.csv"
              className="hidden"
              onChange={(e) => pick(e.target.files?.[0])}
            />
          </div>

          {problem && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>Not saved</AlertTitle>
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          )}

          {preview && <PreviewDetails preview={preview} />}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => { setOpen(false); clearFile() }}>
            Cancel
          </Button>
          <Button disabled={!preview?.can_import || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {preview?.can_import ? `Save ${plural(preview.marks_to_save, "mark")}` : "Save marks"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function PreviewDetails({ preview }: { preview: FydpImportPreview }) {
  const shown = preview.rows.slice(0, ROWS_SHOWN)
  const setUp = preview.columns
    .map((c) => `${c.code} (${Number(c.full_marks)} marks)`)
    .join(", ")
  return (
    <div className="space-y-4">
      <div className="text-xs text-muted-foreground">
        {preview.course_code} {preview.course_title} · {preview.term_name}
        {preview.sheets_read.length > 0 && <> · read {preview.sheets_read.map((s) => `"${s}"`).join(", ")}</>}
        {preview.ignored_headers.length > 0 && <> · not used: {preview.ignored_headers.join(", ")}</>}
      </div>

      {preview.errors.length > 0 ? (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>Fix these in the file and upload it again</AlertTitle>
          <AlertDescription>
            <ul className="list-disc space-y-0.5 pl-4">
              {preview.errors.map((e) => <li key={e}>{e}</li>)}
            </ul>
          </AlertDescription>
        </Alert>
      ) : preview.can_import ? (
        <Alert className="border-emerald-300 bg-emerald-50 text-emerald-900">
          <CheckCircle2 />
          <AlertTitle>
            Ready: {plural(preview.marks_to_save, "mark")} for {plural(preview.students_to_update, "student")} will be
            saved
          </AlertTitle>
          {preview.sets_up_columns && (
            <AlertDescription className="text-emerald-800">
              The course has no FYDP marks set up yet, so this also sets them up from the file: {setUp}.
            </AlertDescription>
          )}
        </Alert>
      ) : null}

      {preview.warnings.length > 0 && (
        <Alert className="border-amber-300 bg-amber-50 text-amber-900">
          <Info />
          <AlertTitle>Good to know</AlertTitle>
          <AlertDescription className="text-amber-800">
            <ul className="list-disc space-y-0.5 pl-4">
              {preview.warnings.map((w) => <li key={w}>{w}</li>)}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      {preview.sections.length > 1 && (
        <div className="overflow-hidden rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 text-left font-medium">Section</th>
                <th className="px-3 py-2 text-right font-medium">Students</th>
                <th className="px-3 py-2 text-right font-medium">In the file</th>
                <th className="px-3 py-2 text-right font-medium">Marks to save</th>
                <th className="px-3 py-2 text-left font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {preview.sections.map((s) => (
                <tr key={s.section_offering_id}>
                  <td className="px-3 py-1.5 font-medium">{s.section_name}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{s.enrolled}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{s.in_file}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums">{s.marks_to_save}</td>
                  <td className="px-3 py-1.5 text-xs text-muted-foreground">{s.reason ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {shown.length > 0 && (
        <div className="max-h-80 overflow-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-muted text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 text-left font-medium">Student ID</th>
                <th className="px-3 py-2 text-left font-medium">Name</th>
                {preview.sections.length > 1 && <th className="px-3 py-2 text-left font-medium">Section</th>}
                {preview.columns.map((c) => (
                  <th key={c.code} className="px-3 py-2 text-right font-medium">
                    {c.code}
                    {c.full_marks != null && <span className="font-normal"> /{Number(c.full_marks)}</span>}
                  </th>
                ))}
                <th className="px-3 py-2 text-left font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {shown.map((r) => (
                <tr key={`${r.sheet}:${r.row}`} className={r.status === "ok" ? "" : "bg-muted/30 text-muted-foreground"}>
                  <td className="px-3 py-1.5 font-mono text-xs">{r.student_id}</td>
                  <td className="px-3 py-1.5">{r.name ?? ""}</td>
                  {preview.sections.length > 1 && <td className="px-3 py-1.5">{r.section_name ?? ""}</td>}
                  {preview.columns.map((c) => (
                    <td key={c.code} className="px-3 py-1.5 text-right tabular-nums">{r.marks[c.code] ?? ""}</td>
                  ))}
                  <td className="px-3 py-1.5 text-xs">
                    {r.status === "unknown" ? (
                      <Badge variant="outline">Not enrolled</Badge>
                    ) : r.status === "skipped" ? (
                      <span title={r.note ?? undefined}>Skipped: {r.note}</span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {preview.rows.length > ROWS_SHOWN && (
            <p className="border-t px-3 py-2 text-xs text-muted-foreground">
              Showing the first {ROWS_SHOWN} of {preview.rows.length} rows.
            </p>
          )}
        </div>
      )}

      {preview.missing_students.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">
            {plural(preview.missing_students.length, "enrolled student")} not in the file
          </summary>
          <p className="mt-2 columns-2 text-xs text-muted-foreground sm:columns-3">
            {preview.missing_students.map((s) => <span key={s} className="block">{s}</span>)}
          </p>
        </details>
      )}
    </div>
  )
}
