"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertCircle, ArrowLeft, Archive, Check, Download, FileUp, Loader2, Pencil, X } from "lucide-react"
import { toast } from "sonner"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { MultiCombobox } from "@/components/ui/multi-combobox"
import { Textarea } from "@/components/ui/textarea"
import { EvidenceStatusBadge, ExpiryBadge, formatDate, formatSize } from "@/components/iqac/badges"
import { criterionOptions, iqacKeys, useAllFrameworkDetails } from "@/components/iqac/use-iqac"
import { DOCUMENT_TYPE_LABELS, iqacApi, type EvidenceDetail, type EvidenceHistoryEntry } from "@/lib/api/iqac"

const ACTIONS: Record<string, string> = {
  IQAC_EVIDENCE_UPLOADED: "Uploaded",
  IQAC_VERSION_UPLOADED: "Uploaded a new version",
  IQAC_EVIDENCE_VERIFIED: "Verified",
  IQAC_EVIDENCE_REJECTED: "Rejected",
  IQAC_LINKS_CHANGED: "Changed the linked criteria",
  IQAC_EVIDENCE_UPDATED: "Edited the details",
  IQAC_EVIDENCE_ARCHIVED: "Archived",
}

function historyDetail(entry: EvidenceHistoryEntry): string | null {
  const d = entry.detail ?? {}
  if (entry.action === "IQAC_LINKS_CHANGED") {
    const parts = []
    const added = (d.added as string[] | undefined) ?? []
    const removed = (d.removed as string[] | undefined) ?? []
    if (added.length) parts.push(`added ${added.join(", ")}`)
    if (removed.length) parts.push(`removed ${removed.join(", ")}`)
    return parts.join("; ") || null
  }
  if (entry.action === "IQAC_VERSION_UPLOADED") return `v${d.version} · ${d.filename}`
  if (entry.action === "IQAC_EVIDENCE_UPLOADED") return (d.filename as string) ?? null
  if (entry.action === "IQAC_EVIDENCE_VERIFIED" || entry.action === "IQAC_EVIDENCE_REJECTED") {
    return [d.version ? `v${d.version}` : null, d.note as string | undefined].filter(Boolean).join(" · ") || null
  }
  return null
}

function useRefresh(id: string) {
  const qc = useQueryClient()
  return (doc?: EvidenceDetail) => {
    if (doc) qc.setQueryData(iqacKeys.detail(id), doc)
    qc.invalidateQueries({ queryKey: iqacKeys.all })
  }
}

function ReviewActions({ doc }: { doc: EvidenceDetail }) {
  const refresh = useRefresh(doc.id)
  const [note, setNote] = useState("")
  const [reason, setReason] = useState("")
  const [rejecting, setRejecting] = useState(false)
  const verify = useMutation({
    mutationFn: () => iqacApi.verify(doc.id, note.trim() || undefined),
    onSuccess: (d) => { toast.success("Verified"); setNote(""); refresh(d) },
  })
  const reject = useMutation({
    mutationFn: () => iqacApi.reject(doc.id, reason.trim()),
    onSuccess: (d) => { toast.success("Rejected; the uploader can see why"); setRejecting(false); setReason(""); refresh(d) },
  })
  return (
    <Card className="border-sky-200 dark:border-sky-900">
      <CardHeader className="pb-3"><CardTitle className="text-base">Review version {doc.current_version}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">
          Open the file, check it is the approved, current document and that it supports each linked criterion.
        </p>
        <Textarea rows={2} placeholder="Note for the record (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => verify.mutate()} disabled={verify.isPending}>
            {verify.isPending ? <Loader2 className="animate-spin" /> : <Check />}
            Verify
          </Button>
          <Dialog open={rejecting} onOpenChange={setRejecting}>
            <DialogTrigger render={<Button size="sm" variant="outline" />}>
              <X /> Reject
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Reject this document</DialogTitle>
                <DialogDescription>Say what is wrong so the department can fix it and upload a new version.</DialogDescription>
              </DialogHeader>
              <Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
                placeholder="e.g. This is the draft; upload the policy as approved by the Academic Council" />
              <DialogFooter>
                <Button variant="outline" onClick={() => setRejecting(false)}>Cancel</Button>
                <Button variant="destructive" onClick={() => reject.mutate()} disabled={reject.isPending || reason.trim().length < 5}>
                  {reject.isPending && <Loader2 className="animate-spin" />}
                  Reject
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </CardContent>
    </Card>
  )
}

function NewVersionDialog({ doc }: { doc: EvidenceDetail }) {
  const refresh = useRefresh(doc.id)
  const [open, setOpen] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [note, setNote] = useState("")
  const upload = useMutation({
    mutationFn: () => iqacApi.addVersion(doc.id, file!, note.trim() || undefined),
    onSuccess: (d) => {
      toast.success(`Version ${d.current_version} uploaded; it waits for review`)
      setOpen(false); setFile(null); setNote(""); refresh(d)
    },
  })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>
        <FileUp /> New version
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Upload a new version</DialogTitle>
          <DialogDescription>
            The earlier versions are kept. The document goes back to the IQAC for review.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <Input type="file" accept=".pdf,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.png,.jpg,.jpeg"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <Textarea rows={2} placeholder="What changed (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={() => upload.mutate()} disabled={!file || upload.isPending}>
            {upload.isPending && <Loader2 className="animate-spin" />}
            Upload
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function CriteriaCard({ doc }: { doc: EvidenceDetail }) {
  const refresh = useRefresh(doc.id)
  const { frameworks } = useAllFrameworkDetails()
  const [editing, setEditing] = useState(false)
  const [chosen, setChosen] = useState<string[]>([])
  const save = useMutation({
    mutationFn: () => iqacApi.setCriteria(doc.id, chosen),
    onSuccess: (d) => { toast.success("Criteria saved"); setEditing(false); refresh(d) },
  })
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle className="text-base">Evidence for</CardTitle>
        {doc.can_edit && !editing && (
          <Button size="sm" variant="ghost" onClick={() => { setChosen(doc.criteria.map((c) => c.id)); setEditing(true) }}>
            <Pencil /> Edit
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {editing ? (
          <>
            <MultiCombobox
              options={criterionOptions(frameworks)}
              values={chosen}
              onValuesChange={setChosen}
              placeholder="Choose criteria"
              searchPlaceholder="Search criteria"
              triggerClassName="w-full"
            />
            <div className="flex gap-2">
              <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending}>
                {save.isPending && <Loader2 className="animate-spin" />}
                Save
              </Button>
              <Button size="sm" variant="outline" onClick={() => setEditing(false)}>Cancel</Button>
            </div>
          </>
        ) : doc.criteria.length === 0 ? (
          <p className="text-sm text-amber-700 dark:text-amber-400">
            Not linked to any criterion yet, so it doesn&apos;t count as evidence anywhere.
          </p>
        ) : (
          <ul className="space-y-2">
            {doc.criteria.map((c) => (
              <li key={c.id} className="flex gap-3 text-sm">
                <span className="w-16 shrink-0 font-mono text-xs text-muted-foreground pt-0.5">
                  {frameworks.length > 1 ? `${c.framework_code} ` : ""}{c.code}
                </span>
                <span>{c.title}</span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-1.5 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right">{children}</span>
    </div>
  )
}

export function EvidenceDetailClient({ id }: { id: string }) {
  const router = useRouter()
  const qc = useQueryClient()
  const { data: doc, isLoading, error } = useQuery({
    queryKey: iqacKeys.detail(id),
    queryFn: () => iqacApi.detail(id),
    retry: false,
  })
  const archive = useMutation({
    mutationFn: () => iqacApi.archive(id),
    onSuccess: () => {
      toast.success("Archived")
      qc.invalidateQueries({ queryKey: iqacKeys.all })
      router.push("/iqac/evidence")
    },
  })

  if (isLoading) return <div className="h-64 animate-pulse rounded-lg bg-muted" />
  if (error || !doc) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>Document not found</AlertTitle>
        <AlertDescription>It may have been archived, or you may not have access to it.</AlertDescription>
      </Alert>
    )
  }

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link href="/iqac/evidence" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-4 w-4" /> Evidence vault
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-2xl font-bold tracking-tight">{doc.title}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <EvidenceStatusBadge status={doc.status} />
              <ExpiryBadge expiry={doc.expiry} validUntil={doc.valid_until} />
              <Badge variant="secondary" className="font-normal">{DOCUMENT_TYPE_LABELS[doc.document_type] ?? doc.document_type}</Badge>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => iqacApi.download(doc.id)}>
              <Download /> Open v{doc.current_version}
            </Button>
            {doc.can_edit && <NewVersionDialog doc={doc} />}
            {doc.can_edit && (
              <Button size="sm" variant="ghost" onClick={() => {
                if (window.confirm("Archive this document? It stops counting as evidence for its criteria.")) archive.mutate()
              }}>
                <Archive /> Archive
              </Button>
            )}
          </div>
        </div>
      </div>

      {doc.status === "REJECTED" && doc.review_note && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Rejected by {doc.reviewed_by_name ?? "the IQAC"}</AlertTitle>
          <AlertDescription>{doc.review_note} Upload a new version to send it for review again.</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {doc.can_review && <ReviewActions doc={doc} />}
          <CriteriaCard doc={doc} />

          <Card>
            <CardHeader className="pb-3"><CardTitle className="text-base">Versions</CardTitle></CardHeader>
            <CardContent className="p-0">
              <ul className="divide-y border-t">
                {doc.versions.map((v) => (
                  <li key={v.id} className="flex items-center gap-3 px-6 py-3">
                    <span className="w-8 font-mono text-xs text-muted-foreground">v{v.version_no}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm">{v.filename}</span>
                      <span className="block text-xs text-muted-foreground">
                        {formatSize(v.size_bytes)} · {v.uploaded_by_name ?? "Unknown"} · {formatDate(v.uploaded_at)}
                        {v.note ? ` · ${v.note}` : ""}
                      </span>
                    </span>
                    <Button size="sm" variant="ghost" onClick={() => iqacApi.download(doc.id, v.id)} aria-label={`Open version ${v.version_no}`}>
                      <Download />
                    </Button>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Details</CardTitle></CardHeader>
            <CardContent className="divide-y">
              <Fact label="Department">{doc.department_name ?? "Institution-wide"}</Fact>
              <Fact label="Owner">{doc.owner_name ?? "—"}</Fact>
              <Fact label="Academic year">{doc.academic_year ?? "—"}</Fact>
              <Fact label="Valid until">{doc.valid_until ? formatDate(doc.valid_until) : "No end date"}</Fact>
              <Fact label="File">{doc.filename} ({formatSize(doc.size_bytes)})</Fact>
              {doc.reviewed_at && (
                <Fact label={doc.status === "VERIFIED" ? "Verified" : "Reviewed"}>
                  {doc.reviewed_by_name ?? "—"}, {formatDate(doc.reviewed_at)}
                </Fact>
              )}
              {doc.description && <p className="pt-2 text-sm text-muted-foreground">{doc.description}</p>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">History</CardTitle></CardHeader>
            <CardContent>
              <ol className="space-y-3">
                {doc.history.map((h, i) => {
                  const detail = historyDetail(h)
                  return (
                    <li key={i} className="text-sm">
                      <p>
                        <span className="font-medium">{ACTIONS[h.action] ?? h.action}</span>
                        {h.actor_name ? <span className="text-muted-foreground"> by {h.actor_name}</span> : null}
                      </p>
                      {detail && <p className="text-xs text-muted-foreground">{detail}</p>}
                      <p className="text-xs text-muted-foreground">{new Date(h.created_at).toLocaleString()}</p>
                    </li>
                  )
                })}
              </ol>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
