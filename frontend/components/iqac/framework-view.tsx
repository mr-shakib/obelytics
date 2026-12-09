import Link from "next/link"
import { ChevronRight } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { COVERAGE_META, CoverageBadge } from "@/components/iqac/badges"
import type { CoverageStatus, FrameworkSummary, IqacCriterion, IqacStandard } from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

const ORDER: CoverageStatus[] = ["MET", "PARTIAL", "PENDING", "EXPIRED", "MISSING"]
const BAR: Record<CoverageStatus, string> = {
  MET: "bg-emerald-500",
  PARTIAL: "bg-amber-400",
  PENDING: "bg-sky-500",
  EXPIRED: "bg-amber-600",
  MISSING: "bg-red-400",
}

function coverageTally(fw: FrameworkSummary): Record<CoverageStatus, number> {
  return { MET: fw.met, PARTIAL: fw.partial, PENDING: fw.pending, EXPIRED: fw.expired, MISSING: fw.missing }
}

/** How many of a framework's criteria have verified, current evidence, and where the rest stand. */
export function ReadinessCard({ fw, label = "Evidence readiness" }: { fw: FrameworkSummary; label?: string }) {
  const tally = coverageTally(fw)
  return (
    <Card>
      <CardContent className="flex flex-col gap-5 pt-6 md:flex-row md:items-center">
        <div className="md:w-48 shrink-0">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
          <p className="mt-1 text-4xl font-semibold tabular-nums">{fw.readiness_pct}%</p>
          <p className="text-sm text-muted-foreground">
            {fw.met} of {fw.criteria} criteria met
          </p>
          {fw.unplanned_gaps > 0 && (
            <Link href="/iqac/plan" className="mt-1 block text-xs text-amber-700 hover:underline dark:text-amber-400">
              {fw.unplanned_gaps} gap{fw.unplanned_gaps === 1 ? "" : "s"} with no activity planned
            </Link>
          )}
        </div>
        <div className="flex-1 space-y-3">
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
            {ORDER.map((s) =>
              tally[s] ? (
                <div
                  key={s}
                  className={BAR[s]}
                  style={{ width: `${(100 * tally[s]) / Math.max(fw.criteria, 1)}%` }}
                  title={`${COVERAGE_META[s].label}: ${tally[s]}`}
                />
              ) : null,
            )}
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
            {ORDER.map((s) => (
              <span key={s} className="flex items-center gap-1.5">
                <span className={cn("h-2.5 w-2.5 rounded-full", BAR[s])} />
                {COVERAGE_META[s].label}
                <span className="font-medium tabular-nums">{tally[s]}</span>
              </span>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

function CriterionRow({ c }: { c: IqacCriterion }) {
  return (
    <>
      <span className="w-12 shrink-0 pt-0.5 font-mono text-xs text-muted-foreground">{c.code}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm">{c.title}</span>
        {c.guidance && <span className="mt-0.5 block text-xs text-muted-foreground">Evidence: {c.guidance}</span>}
      </span>
      <span className="flex shrink-0 items-center gap-2">
        <span className="hidden text-xs tabular-nums text-muted-foreground sm:inline">
          {c.counts.verified}/{c.min_evidence} verified
          {c.counts.pending ? ` · ${c.counts.pending} in review` : ""}
          {c.coverage !== "MET" && c.planned ? ` · ${c.planned} planned` : ""}
        </span>
        <CoverageBadge status={c.coverage} />
      </span>
    </>
  )
}

/**
 * One standard (BAC) or criterion (BAETE) with its criteria and their coverage.
 * Rows open the criterion when `onOpen` is given; otherwise they are read-only.
 */
export function StandardCard({
  standard,
  onlyGaps = false,
  onOpen,
  noun = "Standard",
}: {
  standard: IqacStandard
  onlyGaps?: boolean
  onOpen?: (c: IqacCriterion) => void
  noun?: string
}) {
  const criteria = onlyGaps ? standard.criteria.filter((c) => c.coverage !== "MET") : standard.criteria
  if (onlyGaps && criteria.length === 0) return null
  const pct = standard.total ? (100 * standard.met) / standard.total : 0
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0 pb-3">
        <CardTitle className="text-base">
          <span className="text-muted-foreground">{noun} {standard.code}</span> · {standard.title}
        </CardTitle>
        <div className="flex items-center gap-3 shrink-0">
          <div className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-muted sm:block">
            <div className="h-full bg-emerald-500" style={{ width: `${pct}%` }} />
          </div>
          <span className="text-sm tabular-nums text-muted-foreground">
            {standard.met}/{standard.total} met
          </span>
        </div>
      </CardHeader>
      <CardContent className="p-0">
        <ul className="divide-y border-t">
          {criteria.map((c) => (
            <li key={c.id}>
              {onOpen ? (
                <button
                  type="button"
                  onClick={() => onOpen(c)}
                  className="flex w-full items-start gap-3 px-6 py-3 text-left hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
                >
                  <CriterionRow c={c} />
                  <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                </button>
              ) : (
                <div className="flex w-full items-start gap-3 px-6 py-3">
                  <CriterionRow c={c} />
                </div>
              )}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}
