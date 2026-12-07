"use client"

import { useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"
import { Loader2 } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import {
  FydpCoMarksEditor,
  fydpCoMarksFromCourse,
  fydpCoMarksPayload,
  fydpCoMarksProblem,
  type FydpCoMarksDraft,
} from "@/components/courses/fydp-co-marks-editor"
import { apiClient } from "@/lib/api/client"
import { queryKeys } from "@/lib/query-keys"
import type { FydpCoMark } from "../course-types"

interface Props {
  courseId: string
  saved: FydpCoMark[] | null | undefined
  canEdit: boolean
}

/** An FYDP course's full marks per CO: the marks upload checks files against them. */
export function FydpCoMarksCard({ courseId, saved, canEdit }: Props) {
  const qc = useQueryClient()
  const savedKey = JSON.stringify(saved ?? [])
  const [draft, setDraft] = useState<FydpCoMarksDraft>(() => fydpCoMarksFromCourse(saved))
  const [draftOf, setDraftOf] = useState(savedKey)
  const [problem, setProblem] = useState<string | null>(null)
  // Saved marks changed (loaded, or saved here): start from them again.
  if (draftOf !== savedKey) {
    setDraftOf(savedKey)
    setDraft(fydpCoMarksFromCourse(saved))
  }
  const dirty = JSON.stringify(fydpCoMarksPayload(draft)) !==
    JSON.stringify(fydpCoMarksPayload(fydpCoMarksFromCourse(saved)))

  const save = useMutation({
    mutationFn: async () => {
      await apiClient.PATCH(`/courses/${courseId}` as never, {
        body: { fydp_co_marks: fydpCoMarksPayload(draft) },
      } as never)
    },
    onSuccess: () => {
      toast.success("CO marks saved")
      qc.invalidateQueries({ queryKey: queryKeys.courses.detail(courseId) })
      qc.invalidateQueries({ queryKey: queryKeys.courses.all })
    },
    onError: () => toast.error("Failed to save the CO marks"),
  })

  function submit() {
    const p = fydpCoMarksProblem(draft)
    setProblem(p)
    if (!p) save.mutate()
  }

  return (
    <Card>
      <CardHeader><CardTitle>FYDP CO Marks</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">
          How many marks each CO carries in the FYDP. The FYDP Committee&apos;s marks file is
          checked against them, and a section gets one marksheet column per CO the first time
          marks are uploaded for it. Sections that already have their columns keep them.
        </p>
        {!saved?.length && (
          <p className="text-sm text-amber-700 dark:text-amber-400">
            Not set yet. Until it is, the marks file must give each CO&apos;s full marks in its
            header, for example &quot;CO1 (10)&quot;.
          </p>
        )}
        <FydpCoMarksEditor
          value={draft}
          onChange={(next) => {
            setDraft(next)
            setProblem(null)
          }}
          disabled={!canEdit || save.isPending}
          idPrefix={`course-${courseId}-co`}
        />
        {problem && <p className="text-sm text-destructive">{problem}</p>}
        {canEdit && (
          <Button onClick={submit} disabled={!dirty || save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" />}
            Save CO Marks
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
