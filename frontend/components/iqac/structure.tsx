import Link from "next/link"
import { Fragment } from "react"
import {
  Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator,
} from "@/components/ui/breadcrumb"
import type { Readiness } from "@/lib/api/iqac-structure"
import { cn } from "@/lib/utils"

/** Bar colour for a readiness share: the same thresholds on every IQAC page. */
export function readinessTone(pct: number) {
  if (pct >= 75) return "bg-emerald-500"
  if (pct >= 50) return "bg-sky-500"
  if (pct >= 25) return "bg-amber-400"
  return "bg-red-400"
}

/** One accreditation body's readiness as a labelled bar, or a note when it doesn't apply. */
export function ReadinessMeter({
  label,
  readiness,
  emptyText = "Not applicable",
  className,
}: {
  label: string
  readiness: Readiness | null
  emptyText?: string
  className?: string
}) {
  return (
    <div className={cn("space-y-1", className)}>
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="font-medium">{label}</span>
        {readiness ? (
          <span className="tabular-nums text-muted-foreground" title={`${readiness.met} of ${readiness.criteria} criteria met`}>
            <span className="font-medium text-foreground">{readiness.readiness_pct}%</span> · {readiness.met}/{readiness.criteria}
          </span>
        ) : (
          <span className="text-muted-foreground">{emptyText}</span>
        )}
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
        {readiness && (
          <div
            className={cn("h-full rounded-full", readinessTone(readiness.readiness_pct))}
            style={{ width: `${Math.max(readiness.readiness_pct, readiness.readiness_pct ? 2 : 0)}%` }}
          />
        )}
      </div>
    </div>
  )
}

export type Crumb = { label: string; href?: string }

export function IqacBreadcrumb({ items }: { items: Crumb[] }) {
  return (
    <Breadcrumb className="mb-3">
      <BreadcrumbList>
        {items.map((item, i) => (
          <Fragment key={i}>
            {i > 0 && <BreadcrumbSeparator />}
            <BreadcrumbItem>
              {item.href ? (
                <BreadcrumbLink render={<Link href={item.href} />}>{item.label}</BreadcrumbLink>
              ) : (
                <BreadcrumbPage>{item.label}</BreadcrumbPage>
              )}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  )
}

/**
 * A sidebar page (evidence, work plan, CQI register, surveys) shown inside one department's
 * page: locked to that department. `basePath` is the department page's URL.
 */
export type DepartmentScope = { departmentId: string; basePath: string }

/**
 * The page title, or inside a department page (which has its own title) a section heading.
 */
export function SectionHeader({
  scoped,
  title,
  description,
  actions,
}: {
  scoped: boolean
  title: string
  description?: React.ReactNode
  actions?: React.ReactNode
}) {
  const Heading = scoped ? "h2" : "h1"
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <div className="min-w-0 flex-1">
        <Heading className={cn("font-bold tracking-tight", scoped ? "text-xl" : "text-2xl")}>{title}</Heading>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}
