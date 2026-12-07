"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { AlertCircle, Download, FileSpreadsheet, Upload } from "lucide-react"
import { PageHeader } from "@/components/shared/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { FydpMarksUploadDialog } from "@/components/courses/fydp-marks-upload-dialog"
import { usePermission } from "@/hooks/use-permission"
import { fydpMarksApi, type FydpCourse } from "@/lib/api/fydp-marks"

const marksText = (value: string | number) => {
  const n = Number(value)
  return Number.isInteger(n) ? String(n) : n.toFixed(2)
}

const STEPS = [
  { icon: Download, title: "Download the template", text: "Choose the course and semester. The template lists every enrolled student with one column per CO and its full marks." },
  { icon: FileSpreadsheet, title: "Fill in the marks", text: "One row per student ID, a mark in each CO column. Write A in every CO for a student who was absent." },
  { icon: Upload, title: "Upload and confirm", text: "The file is checked first: students are matched by ID and marks against each CO's full marks. Nothing is saved until you confirm." },
]

function CourseCard({ course, canOpenCourse }: { course: FydpCourse; canOpenCourse: boolean }) {
  const total = course.co_marks.reduce((sum, m) => sum + Number(m.max_marks), 0)
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
        <div className="min-w-0">
          <CardTitle className="text-base">
            {canOpenCourse ? (
              <Link href={`/courses/${course.id}/overview`} className="hover:underline">
                {course.code}
              </Link>
            ) : (
              course.code
            )}{" "}
            <span className="font-normal text-muted-foreground">· {course.title}</span>
          </CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            {course.terms === 0
              ? "No sections yet"
              : `Sections in ${course.terms} semester${course.terms === 1 ? "" : "s"}`}
          </p>
        </div>
        {course.terms > 0 && <FydpMarksUploadDialog courseId={course.id} />}
      </CardHeader>
      <CardContent>
        {course.co_marks.length > 0 ? (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {course.co_marks.map((m) => (
                <Badge key={m.code} variant="secondary" className="font-normal tabular-nums">
                  {m.code} <span className="ml-1 font-medium">{marksText(m.max_marks)}</span>
                </Badge>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              {course.co_marks.length} CO{course.co_marks.length === 1 ? "" : "s"} · {marksText(total)} marks in all
            </p>
          </div>
        ) : (
          <p className="text-sm text-amber-700 dark:text-amber-400">
            The CO-wise full marks are not set for this course yet. Ask the program coordinator to set
            them on the course page, or write them in the file&apos;s headers, for example &quot;CO1 (10)&quot;.
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** The FYDP Committee's page: upload each FYDP course's final marks per CO. */
export function FydpMarksClient() {
  const canOpenCourse = usePermission("curriculum.read")
  const { data: courses = [], isLoading, error } = useQuery({
    queryKey: ["fydp-marks", "courses"],
    queryFn: fydpMarksApi.courses,
  })

  return (
    <div className="space-y-6">
      <PageHeader
        title="FYDP Marks"
        description="Upload the final FYDP marks per CO for each FYDP course. Marks go to each student's own section and results."
      />

      <div className="grid gap-3 md:grid-cols-3">
        {STEPS.map((step, i) => (
          <div key={step.title} className="flex gap-3 rounded-lg border bg-muted/20 p-3">
            <step.icon className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
            <div>
              <p className="text-sm font-medium">{i + 1}. {step.title}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{step.text}</p>
            </div>
          </div>
        ))}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          <div className="h-28 animate-pulse rounded-lg bg-muted" />
          <div className="h-28 animate-pulse rounded-lg bg-muted" />
        </div>
      ) : error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Couldn&apos;t load the FYDP courses</AlertTitle>
          <AlertDescription>{(error as Error).message}</AlertDescription>
        </Alert>
      ) : courses.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          There are no FYDP courses yet. A course becomes an FYDP course when it is created with the
          course type &quot;FYDP (Final Year Design Project)&quot;.
        </p>
      ) : (
        <div className="space-y-3">
          {courses.map((course) => (
            <CourseCard key={course.id} course={course} canOpenCourse={canOpenCourse} />
          ))}
        </div>
      )}
    </div>
  )
}
