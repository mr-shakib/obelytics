import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type {
  ActivityStatus, CoverageStatus, CqiStatus, EvidenceStatus, ExpiryState, PlanStatus, SurveyStatus,
} from "@/lib/api/iqac"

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

export const ACTIVITY_STATUS_META: Record<ActivityStatus, { label: string; className: string }> = {
  PLANNED: { label: "Planned", className: "border-border bg-muted text-muted-foreground" },
  IN_PROGRESS: { label: "In progress", className: BLUE },
  DONE: { label: "Done", className: GREEN },
  CANCELLED: { label: "Cancelled", className: "border-border bg-muted text-muted-foreground line-through" },
}

export const PLAN_STATUS_META: Record<PlanStatus, { label: string; className: string }> = {
  DRAFT: { label: "Draft", className: AMBER },
  APPROVED: { label: "Approved", className: GREEN },
  CLOSED: { label: "Closed", className: "border-border bg-muted text-muted-foreground" },
}

const GREY = "border-border bg-muted text-muted-foreground"
const VIOLET = "border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900 dark:bg-violet-950/40 dark:text-violet-300"

export const CQI_STATUS_META: Record<CqiStatus, { label: string; className: string; hint: string }> = {
  IDENTIFIED: { label: "Identified", className: AMBER, hint: "Raised; the root cause and action are not written yet" },
  PLANNED: { label: "Action planned", className: BLUE, hint: "Root cause found and action planned; being carried out" },
  IMPLEMENTED: { label: "Awaiting review", className: VIOLET, hint: "Done, with evidence; the IQAC checks whether it worked" },
  CLOSED: { label: "Closed", className: GREEN, hint: "Reviewed as effective" },
  DROPPED: { label: "Dropped", className: `${GREY} line-through`, hint: "Dropped with a reason" },
}

export function CqiStatusBadge({ status, overdue, cycle }: { status: CqiStatus; overdue?: boolean; cycle?: number }) {
  const meta = CQI_STATUS_META[status]
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <Badge variant="outline" title={meta.hint} className={cn("font-normal", meta.className)}>{meta.label}</Badge>
      {cycle && cycle > 1 ? (
        <Badge variant="outline" title="Reviewed as not effective before; this is a new attempt" className={cn("font-normal", AMBER)}>
          Cycle {cycle}
        </Badge>
      ) : null}
      {overdue && <Badge variant="outline" className={cn("font-normal", RED)}>Overdue</Badge>}
    </span>
  )
}

export const SURVEY_STATUS_META: Record<SurveyStatus, { label: string; className: string }> = {
  DRAFT: { label: "Draft", className: AMBER },
  OPEN: { label: "Open", className: GREEN },
  CLOSED: { label: "Closed", className: GREY },
}

export function SurveyStatusBadge({ status }: { status: SurveyStatus }) {
  const meta = SURVEY_STATUS_META[status]
  return <Badge variant="outline" className={cn("font-normal", meta.className)}>{meta.label}</Badge>
}

export function ActivityStatusBadge({ status, overdue }: { status: ActivityStatus; overdue?: boolean }) {
  const meta = ACTIVITY_STATUS_META[status]
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <Badge variant="outline" className={cn("font-normal", meta.className)}>{meta.label}</Badge>
      {overdue && <Badge variant="outline" className={cn("font-normal", RED)}>Overdue</Badge>}
    </span>
  )
}

export function PlanStatusBadge({ status }: { status: PlanStatus }) {
  const meta = PLAN_STATUS_META[status]
  return <Badge variant="outline" className={cn("font-normal", meta.className)}>{meta.label}</Badge>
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
