"use client"

import { useRef, useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Loader2, Upload } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { MultiCombobox } from "@/components/ui/multi-combobox"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { DOCUMENT_TYPE_LABELS, iqacApi, type EvidenceDetail } from "@/lib/api/iqac"
import { criterionOptions, iqacKeys, useAllFrameworkDetails, useIqacDepartments, useIqacMe } from "./use-iqac"

const ACCEPT = ".pdf,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.png,.jpg,.jpeg"
const MAX_BYTES = 10 * 1024 * 1024
const NO_DEPARTMENT = "__institution__"

function titleFromFilename(name: string) {
  const stem = name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim()
  return stem ? stem.charAt(0).toUpperCase() + stem.slice(1) : ""
}

function currentAcademicYear() {
  const now = new Date()
  const start = now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1
  return `${start}-${start + 1}`
}

interface Props {
  /** Criteria to start with, e.g. when uploading from a criterion. */
  criterionIds?: string[]
  label?: string
  size?: "sm" | "default"
  variant?: "default" | "outline"
  onUploaded?: (doc: EvidenceDetail) => void
}

/** Upload a document to the evidence repository and link it to the criteria it supports. */
export function EvidenceUploadDialog({ criterionIds = [], label = "Upload evidence", size = "sm", variant = "default", onUploaded }: Props) {
  const qc = useQueryClient()
  const { data: me } = useIqacMe()
  const { data: departments = [] } = useIqacDepartments()
  const { frameworks } = useAllFrameworkDetails()
  const fileInput = useRef<HTMLInputElement>(null)

  const [open, setOpen] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState("")
  const [type, setType] = useState("POLICY")
  const [departmentId, setDepartmentId] = useState(NO_DEPARTMENT)
  const [academicYear, setAcademicYear] = useState(currentAcademicYear)
  const [validUntil, setValidUntil] = useState("")
  const [description, setDescription] = useState("")
  const [criteria, setCriteria] = useState<string[]>(criterionIds)
  const [problem, setProblem] = useState<string | null>(null)

  const ownDepartment = departments.find((d) => d.id === me?.department_id)

  function reset() {
    setFile(null)
    setTitle("")
    setType("POLICY")
    setDepartmentId(NO_DEPARTMENT)
    setAcademicYear(currentAcademicYear())
    setValidUntil("")
    setDescription("")
    setCriteria(criterionIds)
    setProblem(null)
    if (fileInput.current) fileInput.current.value = ""
  }

  const upload = useMutation({
    mutationFn: () =>
      iqacApi.upload({
        file: file!,
        title: title.trim(),
        document_type: type,
        description: description.trim() || undefined,
        department_id: me?.can_review && departmentId !== NO_DEPARTMENT ? departmentId : undefined,
        academic_year: academicYear.trim() || undefined,
        valid_until: validUntil || undefined,
        criterion_ids: criteria,
      }),
    onSuccess: (doc) => {
      toast.success("Uploaded. It now waits for IQAC review.")
      qc.invalidateQueries({ queryKey: iqacKeys.all })
      setOpen(false)
      reset()
      onUploaded?.(doc)
    },
  })

  function submit() {
    if (!file) return setProblem("Choose a file")
    if (file.size > MAX_BYTES) return setProblem("The file is larger than 10 MB")
    if (!title.trim()) return setProblem("Give the document a title")
    if (academicYear.trim() && !/^\d{4}(-\d{2}(\d{2})?)?$/.test(academicYear.trim())) {
      return setProblem("Write the academic year like 2025-2026")
    }
    setProblem(null)
    upload.mutate()
  }

  if (!me?.can_upload) return null

  return (
    <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) reset() }}>
      <DialogTrigger render={<Button size={size} variant={variant} />}>
        <Upload />
        {label}
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Upload evidence</DialogTitle>
          <DialogDescription>
            Upload a document once and link it to every criterion it supports. The IQAC reviews it
            before it counts.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="iqac-file">File</Label>
            <Input
              id="iqac-file"
              ref={fileInput}
              type="file"
              accept={ACCEPT}
              onChange={(e) => {
                const chosen = e.target.files?.[0] ?? null
                setFile(chosen)
                if (chosen && !title.trim()) setTitle(titleFromFilename(chosen.name))
              }}
            />
            <p className="text-xs text-muted-foreground">PDF, Word, Excel, PowerPoint, text or image; up to 10 MB.</p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="iqac-title">Title</Label>
            <Input id="iqac-title" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Class size policy (approved 2025)" />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Document type</Label>
              <Select value={type} onValueChange={(v) => v && setType(v as string)}>
                <SelectTrigger className="w-full">
                  <SelectValue>{DOCUMENT_TYPE_LABELS[type]}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {(me.document_types ?? Object.keys(DOCUMENT_TYPE_LABELS)).map((t) => (
                    <SelectItem key={t} value={t}>{DOCUMENT_TYPE_LABELS[t] ?? t}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Department</Label>
              {me.can_review ? (
                <Select value={departmentId} onValueChange={(v) => v && setDepartmentId(v as string)}>
                  <SelectTrigger className="w-full">
                    <SelectValue>
                      {departmentId === NO_DEPARTMENT
                        ? "Institution-wide"
                        : departments.find((d) => d.id === departmentId)?.name}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NO_DEPARTMENT}>Institution-wide</SelectItem>
                    {departments.map((d) => (
                      <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : (
                <p className="flex h-8 items-center text-sm text-muted-foreground">
                  {ownDepartment?.name ?? "Institution-wide"}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="iqac-year">Academic year</Label>
              <Input id="iqac-year" value={academicYear} onChange={(e) => setAcademicYear(e.target.value)}
                placeholder="2025-2026" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="iqac-valid">Valid until <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input id="iqac-valid" type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label>Evidence for criteria</Label>
            <MultiCombobox
              options={criterionOptions(frameworks)}
              values={criteria}
              onValuesChange={setCriteria}
              placeholder="Choose the criteria this document supports"
              searchPlaceholder="Search criteria, e.g. 1-3 or harassment"
              triggerClassName="w-full"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="iqac-desc">Notes <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea id="iqac-desc" rows={2} value={description} onChange={(e) => setDescription(e.target.value)}
              placeholder="What the document shows, who approved it, where the original is kept" />
          </div>

          {problem && <p className="text-sm text-destructive">{problem}</p>}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)} disabled={upload.isPending}>Cancel</Button>
          <Button onClick={submit} disabled={upload.isPending}>
            {upload.isPending && <Loader2 className="animate-spin" />}
            Upload
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
