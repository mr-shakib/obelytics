import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type { CoverageStatus, EvidenceStatus, ExpiryState } from "@/lib/api/iqac"

const GREEN = "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
const AMBER = "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300"
const BLUE = "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-300"
const RED = "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300"

export const COVERAGE_META: Record<CoverageStatus, { label: string; className: string; hint: string }> = {
  MET: { label: "Met", className: GREEN, hint: "Enough verified, current evidence" },
  PARTIAL: { label: "Partial", className: AMBER, hint: "Some verified evidence, fewer documents than required" },
  PENDING: { label: "In review", className: BLUE, hint: "Evidence uploaded, waiting for IQAC review" },
  EXPIRED: { label: "Expired", className: AMBER, hint: "The verified evidence is past its validity date" },
  MISSING: { label: "Missing", className: RED, hint: "No usable evidence yet" },
}

export const EVIDENCE_STATUS_META: Record<EvidenceStatus, { label: string; className: string }> = {
  PENDING_REVIEW: { label: "Waiting for review", className: BLUE },
  VERIFIED: { label: "Verified", className: GREEN },
  REJECTED: { label: "Rejected", className: RED },
}

export function CoverageBadge({ status, className }: { status: CoverageStatus; className?: string }) {
  const meta = COVERAGE_META[status]
  return (
    <Badge variant="outline" title={meta.hint} className={cn("font-normal", meta.className, className)}>
      {meta.label}
    </Badge>
  )
}

export function EvidenceStatusBadge({ status }: { status: EvidenceStatus }) {
  const meta = EVIDENCE_STATUS_META[status]
  return (
    <Badge variant="outline" className={cn("font-normal", meta.className)}>
      {meta.label}
    </Badge>
  )
}

export function ExpiryBadge({ expiry, validUntil }: { expiry: ExpiryState | null; validUntil: string | null }) {
  if (!expiry) return null
  return (
    <Badge variant="outline" className={cn("font-normal", expiry === "EXPIRED" ? RED : AMBER)}>
      {expiry === "EXPIRED" ? "Expired" : "Expires"} {validUntil ? formatDate(validUntil) : ""}
    </Badge>
  )
}

export function formatDate(value: string) {
  return new Date(value.length === 10 ? `${value}T00:00:00` : value).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  })
}

export function formatSize(bytes: number | null) {
  if (bytes == null) return ""
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
