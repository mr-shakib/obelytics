"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { AlertCircle, ListChecks, Search } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { DepartmentPicker } from "@/components/iqac/department-picker"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { EVIDENCE_STATUS_META, EvidenceStatusBadge, ExpiryBadge, formatDate } from "@/components/iqac/badges"
import { EvidenceUploadDialog } from "@/components/iqac/evidence-upload-dialog"
import { SectionHeader, type DepartmentScope } from "@/components/iqac/structure"
import { iqacKeys, useIqacMe } from "@/components/iqac/use-iqac"
import {
  DOCUMENT_TYPE_LABELS,
  iqacApi,
  type EvidenceFilters,
  type EvidenceStatus,
  type ExpiryState,
} from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const ALL = "__all__"

type Tile = { key: string; label: string; value: number; filter: Partial<EvidenceFilters>; tone?: string }

/**
 * Every evidence document the user may see, with review status and expiry. With `scope`,
 * one department's own documents, inside its department page.
 */
export function EvidenceVaultClient({ scope }: { scope?: DepartmentScope } = {}) {
  const router = useRouter()
  const { data: me } = useIqacMe()
  const [status, setStatus] = useState<EvidenceStatus | undefined>()
  const [expiry, setExpiry] = useState<ExpiryState | undefined>()
  const [pickedDepartment, setDepartmentId] = useState(ALL)
  const departmentId = scope?.departmentId ?? pickedDepartment
  const [documentType, setDocumentType] = useState(ALL)
  const [search, setSearch] = useState("")

  const filters: EvidenceFilters = {
    status,
    expiry,
    department_id: departmentId === ALL ? undefined : departmentId,
    document_type: documentType === ALL ? undefined : documentType,
    q: search.trim() || undefined,
  }
  const { data: docs = [], isLoading, error } = useQuery({
    queryKey: iqacKeys.evidence(filters),
    queryFn: () => iqacApi.evidence(filters),
  })
  const { data: counts } = useQuery({
    queryKey: iqacKeys.counts(scope?.departmentId),
    queryFn: () => iqacApi.counts(scope?.departmentId),
  })
  // Only reviewers choose a department when uploading; anyone else's upload is filed under their own.
  const canUpload = !!me && (scope
    ? me.can_review || (me.can_upload && me.department_id === scope.departmentId)
    : me.can_upload)

  const tiles: Tile[] = counts
    ? [
        { key: "all", label: "All documents", value: counts.total, filter: {} },
        { key: "review", label: "Waiting for review", value: counts.pending_review, filter: { status: "PENDING_REVIEW" }, tone: "text-sky-700 dark:text-sky-300" },
        { key: "verified", label: "Verified", value: counts.verified, filter: { status: "VERIFIED" }, tone: "text-emerald-700 dark:text-emerald-300" },
        { key: "rejected", label: "Rejected", value: counts.rejected, filter: { status: "REJECTED" }, tone: "text-red-700 dark:text-red-300" },
        { key: "expiring", label: "Expiring in 60 days", value: counts.expiring, filter: { expiry: "EXPIRING" }, tone: "text-amber-700 dark:text-amber-300" },
        { key: "expired", label: "Expired", value: counts.expired, filter: { expiry: "EXPIRED" }, tone: "text-amber-800 dark:text-amber-400" },
      ]
    : []
  const activeTile = tiles.find((t) => (t.filter.status ?? null) === (status ?? null) && (t.filter.expiry ?? null) === (expiry ?? null))

  return (
    <div className="space-y-6">
      <SectionHeader
        scoped={!!scope}
        title="Evidence Vault"
        description={scope
          ? "This department's own documents. Institution-wide documents also count toward its readiness; they are in the institution's Evidence Vault."
          : "Quality evidence from every department: uploaded once, versioned, reviewed by the IQAC and linked to the criteria it supports."}
        actions={
          <>
            <Link href={scope?.basePath ?? "/iqac/standards"}>
              <Button size="sm" variant="outline"><ListChecks /> Standards</Button>
            </Link>
            {(canUpload || !scope) && (
              <EvidenceUploadDialog departmentId={scope?.departmentId}
                onUploaded={(doc) => router.push(`/iqac/evidence/${doc.id}`)} />
            )}
          </>
        }
      />

      {tiles.length > 0 && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {tiles.map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => { setStatus(t.filter.status); setExpiry(t.filter.expiry) }}
              className={cn(
                "rounded-lg border p-3 text-left transition-colors hover:bg-muted/50",
                activeTile?.key === t.key && "border-primary ring-1 ring-primary",
              )}
            >
              <p className="text-xs text-muted-foreground">{t.label}</p>
              <p className={cn("mt-1 text-2xl font-semibold tabular-nums", t.tone)}>{t.value}</p>
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <Search className="absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input className="pl-8" placeholder="Search titles and notes" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Select value={status ?? ALL} onValueChange={(v) => setStatus(v === ALL || !v ? undefined : (v as EvidenceStatus))}>
          <SelectTrigger className="w-48">
            <SelectValue>{status ? EVIDENCE_STATUS_META[status].label : "Any status"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any status</SelectItem>
            {(Object.keys(EVIDENCE_STATUS_META) as EvidenceStatus[]).map((s) => (
              <SelectItem key={s} value={s}>{EVIDENCE_STATUS_META[s].label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        {!scope && (
          <DepartmentPicker value={departmentId} onChange={setDepartmentId} allValue={ALL} allLabel="Every department" className="w-56" />
        )}
        <Select value={documentType} onValueChange={(v) => v && setDocumentType(v as string)}>
          <SelectTrigger className="w-40">
            <SelectValue>{documentType === ALL ? "Any type" : DOCUMENT_TYPE_LABELS[documentType]}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any type</SelectItem>
            {Object.entries(DOCUMENT_TYPE_LABELS).map(([value, label]) => (
              <SelectItem key={value} value={value}>{label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the evidence</AlertTitle>
          <AlertDescription>{(error as Error).message}</AlertDescription>
        </Alert>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Document</TableHead>
                {!scope && <TableHead className="hidden md:table-cell">Department</TableHead>}
                <TableHead className="hidden lg:table-cell">Criteria</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden sm:table-cell text-right">Updated</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <TableRow>
                  <TableCell colSpan={scope ? 4 : 5}><div className="h-10 animate-pulse rounded bg-muted" /></TableCell>
                </TableRow>
              ) : docs.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={scope ? 4 : 5} className="py-10 text-center text-sm text-muted-foreground">
                    No documents match these filters.
                  </TableCell>
                </TableRow>
              ) : (
                docs.map((doc) => (
                  <TableRow
                    key={doc.id}
                    className="cursor-pointer"
                    onClick={() => router.push(`/iqac/evidence/${doc.id}`)}
                  >
                    <TableCell className="max-w-sm whitespace-normal">
                      <Link href={`/iqac/evidence/${doc.id}`} className="font-medium hover:underline" onClick={(e) => e.stopPropagation()}>
                        {doc.title}
                      </Link>
                      <p className="text-xs text-muted-foreground">
                        {DOCUMENT_TYPE_LABELS[doc.document_type] ?? doc.document_type}
                        {doc.academic_year ? ` · ${doc.academic_year}` : ""} · v{doc.current_version}
                      </p>
                    </TableCell>
                    {!scope && (
                      <TableCell className="hidden md:table-cell text-sm">{doc.department_name ?? "Institution-wide"}</TableCell>
                    )}
                    <TableCell className="hidden lg:table-cell">
                      {doc.criteria.length === 0 ? (
                        <span className="text-xs text-amber-700 dark:text-amber-400">Not linked</span>
                      ) : (
                        <div className="flex flex-wrap gap-1">
                          {doc.criteria.slice(0, 4).map((c) => (
                            <Badge key={c.id} variant="secondary" className="font-mono font-normal" title={c.title}>{c.code}</Badge>
                          ))}
                          {doc.criteria.length > 4 && (
                            <Badge variant="secondary" className="font-normal">+{doc.criteria.length - 4}</Badge>
                          )}
                        </div>
                      )}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-col items-start gap-1">
                        <EvidenceStatusBadge status={doc.status} />
                        <ExpiryBadge expiry={doc.expiry} validUntil={doc.valid_until} />
                      </div>
                    </TableCell>
                    <TableCell className="hidden sm:table-cell text-right text-sm text-muted-foreground">
                      {formatDate(doc.updated_at)}
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}
