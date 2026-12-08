"use client"

import { BookOpen } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { useStudentData } from "@/lib/student-data"
import { useI18n } from "@/lib/i18n"

interface Curriculum {
  program_name: string
  curriculum_name: string
  version: string
  effective_year: number
  // term is null for a course in the curriculum's elective pool
  courses: { code: string; title: string; credits: number; term: number | null; type: string; is_elective: boolean }[]
}

const ELECTIVES = "electives"

export function MyCurriculumClient() {
  const { t } = useI18n()
  const tc = t.student.curriculum
  const { data, isLoading } = useStudentData<Curriculum | null>("curriculum")

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-48" />
        {[...Array(4)].map((_, i) => <Skeleton key={i} className="h-20 w-full" />)}
      </div>
    )
  }

  if (!data) return <p className="text-muted-foreground text-sm">{tc.none}</p>

  // Group courses by semester; the elective pool comes last.
  const byTerm = data.courses.reduce<Record<string, typeof data.courses>>((acc, c) => {
    ;(acc[c.term === null ? ELECTIVES : String(c.term)] ??= []).push(c)
    return acc
  }, {})
  const order = (term: string) => (term === ELECTIVES ? Infinity : Number(term))

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">{data.program_name}</h1>
        <p className="text-muted-foreground text-sm mt-1">
          {tc.effective(data.curriculum_name, data.version, String(data.effective_year))}
        </p>
      </div>

      {Object.entries(byTerm)
        .sort(([a], [b]) => order(a) - order(b))
        .map(([term, courses]) => (
          <div key={term}>
            <h2 className="font-semibold text-base mb-3 flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-primary" />
              {term === ELECTIVES ? tc.electives : tc.term(term)}
            </h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {courses.map((c) => (
                <Card key={c.code} className="p-0">
                  <CardContent className="p-4 flex items-start justify-between">
                    <div>
                      <p className="font-medium text-sm">{c.title}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">{c.code} · {tc.credits(c.credits)}</p>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <Badge variant="secondary" className="text-xs">{c.type}</Badge>
                      {c.is_elective && <Badge variant="outline" className="text-xs">{tc.elective}</Badge>}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          </div>
        ))}
    </div>
  )
}
