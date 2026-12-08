"use client"

import { useEffect, useState } from "react"
import dynamic from "next/dynamic"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Search } from "lucide-react"
import { Card, CardContent } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"
import { useI18n } from "@/lib/i18n"
import { PublicStudentProvider, StudentNotFoundError, useStudentData } from "@/lib/student-data"
import { LookupForm } from "../lookup-form"

// The very pages a signed-in student sees, reading the student's records by ID.
const MyResultsClient = dynamic(() => import("@/app/(student)/my-results/my-results-client").then((m) => m.MyResultsClient))
const MyCoursesClient = dynamic(() => import("@/app/(student)/my-courses/my-courses-client").then((m) => m.MyCoursesClient))
const MyCurriculumClient = dynamic(() =>
  import("@/app/(student)/my-curriculum/my-curriculum-client").then((m) => m.MyCurriculumClient),
)
const MySkillsClient = dynamic(() => import("@/app/(student)/my-skills/my-skills-client").then((m) => m.MySkillsClient))

const TABS = ["results", "courses", "curriculum", "skills"] as const
type Tab = (typeof TABS)[number]

interface PublicResults {
  student_id_number: string
  full_name: string
  program_name: string | null
  batch_name: string | null
  results: { co_results: { is_threshold_met: boolean }[] }[]
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("")
}

export function PublicStudentClient({ uid }: { uid: string }) {
  return (
    <PublicStudentProvider studentId={uid}>
      <PublicStudent uid={uid} />
    </PublicStudentProvider>
  )
}

function PublicStudent({ uid }: { uid: string }) {
  const { t } = useI18n()
  const tl = t.student.lookup
  const router = useRouter()
  // Open the tab named in the link (/result/<id>#courses); the tabs keep the link in step.
  // The server renders the loading state, which has no tabs, so reading the hash here is safe.
  const [tab, setTab] = useState<Tab>(() => {
    const fromHash = (typeof window === "undefined" ? "" : window.location.hash.slice(1)) as Tab
    return TABS.includes(fromHash) ? fromHash : "results"
  })
  const { data, isLoading, error } = useStudentData<PublicResults>("results")

  // Show the student's ID as stored, so the address can be shared as is.
  useEffect(() => {
    if (data && data.student_id_number !== uid) {
      router.replace(`/result/${encodeURIComponent(data.student_id_number)}${window.location.hash}`)
    }
  }, [data, uid, router])

  function open(next: Tab) {
    setTab(next)
    window.history.replaceState(null, "", next === "results" ? window.location.pathname : `#${next}`)
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-10 w-80" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="max-w-2xl py-6 space-y-4">
        <p className="text-sm text-destructive">{error instanceof StudentNotFoundError ? tl.notFound : tl.failed}</p>
        <LookupForm initial={uid} autoFocus />
      </div>
    )
  }

  const allCos = data.results.flatMap((c) => c.co_results)
  const metCos = allCos.filter((o) => o.is_threshold_met).length
  const attainmentRate = allCos.length ? Math.round((metCos / allCos.length) * 100) : 0
  const subtitle = [data.program_name, data.batch_name].filter(Boolean).join(" · ")

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="py-5 flex items-center gap-4 flex-wrap">
          <div className="w-12 h-12 rounded-full bg-primary text-primary-foreground grid place-items-center font-bold shrink-0">
            {initials(data.full_name)}
          </div>
          <div className="min-w-0">
            <p className="font-bold leading-tight">{data.full_name}</p>
            <p className="text-xs text-muted-foreground font-mono mt-0.5">{tl.id(data.student_id_number)}</p>
            {subtitle && <p className="text-xs text-muted-foreground mt-0.5">{subtitle}</p>}
          </div>
          <div className="ml-auto flex items-center gap-6">
            {data.results.length > 0 && (
              <>
                <Stat label={tl.courses} value={String(data.results.length)} />
                <Stat label={tl.outcomesMet} value={`${metCos}/${allCos.length}`} />
                <Stat label={tl.attainment} value={`${attainmentRate}%`} />
              </>
            )}
            <Link
              href="/result"
              className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground print:hidden"
            >
              <Search className="h-4 w-4" /> {tl.another}
            </Link>
          </div>
        </CardContent>
      </Card>

      <nav className="flex gap-1 overflow-x-auto border-b print:hidden" aria-label={tl.title}>
        {TABS.map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => open(key)}
            aria-current={tab === key ? "page" : undefined}
            className={cn(
              "shrink-0 whitespace-nowrap px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors",
              tab === key
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {tl.tabs[key]}
          </button>
        ))}
      </nav>

      {tab === "results" && <MyResultsClient />}
      {tab === "courses" && <MyCoursesClient />}
      {tab === "curriculum" && <MyCurriculumClient />}
      {tab === "skills" && <MySkillsClient />}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</p>
      <p className="text-xl font-bold tabular-nums">{value}</p>
    </div>
  )
}
