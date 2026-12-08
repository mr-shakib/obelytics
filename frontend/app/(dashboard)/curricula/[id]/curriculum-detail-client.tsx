"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { toast } from "sonner"
import { Loader2, Plus, Archive, Trash2 } from "lucide-react"
import { useRouter } from "next/navigation"
import type { ColumnDef } from "@tanstack/react-table"

import { PageHeader } from "@/components/shared/page-header"
import { DataTable } from "@/components/shared/data-table"
import { PermissionGate } from "@/components/shared/permission-gate"
import { ConfirmDialog } from "@/components/shared/confirm-dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
  DialogFooter,
} from "@/components/ui/dialog"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { apiClient } from "@/lib/api/client"
import { queryKeys } from "@/lib/query-keys"
import { useAuthStore } from "@/lib/stores/auth-store"

type Curriculum = {
  id: string
  program_id: string
  name: string
  effective_year: number
  version_number: number
  status: string
  threshold_co_score_pct: string | number
  po_target_pct: string | number
}

type Program = { id: string; title?: string; name?: string; acronym?: string }

function programLabel(p: Program) {
  const title = p.title ?? p.name ?? ""
  return p.acronym ? `${p.acronym} — ${title}` : title || p.id
}

type TermDefinition = {
  id: string
  term_number: number
  name: string
  total_credit_hours: number | null
  /** How many electives (from the elective pool) students take this semester. */
  elective_slots: number
}

type CourseSlot = {
  id: string
  /** null: an elective in the curriculum's elective pool. */
  curriculum_term_definition_id: string | null
  course_id: string
  is_elective: boolean
}

const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

type Course = {
  id: string
  code: string
  title: string
  credits: number
}

const editSchema = z.object({
  name: z.string().min(1, "Name is required").max(255),
  threshold_co_score_pct: z.number({ error: "0–100" }).min(0, "0–100").max(100, "0–100"),
  po_target_pct: z.number({ error: "0–100" }).min(0, "0–100").max(100, "0–100"),
})
type EditValues = z.infer<typeof editSchema>

const addTermSchema = z.object({
  term_number: z.number().int().min(1).max(20),
  name: z.string().min(1, "Name is required").max(100),
  total_credit_hours: z.number().int().min(0).optional(),
})
type AddTermValues = z.infer<typeof addTermSchema>

const addCourseSlotSchema = z
  .object({
    kind: z.enum(["CORE", "ELECTIVE"]),
    curriculum_term_definition_id: z.string().optional(),
    course_id: z.string().min(1, "Course is required"),
  })
  .refine((v) => v.kind === "ELECTIVE" || !!v.curriculum_term_definition_id, {
    path: ["curriculum_term_definition_id"],
    message: "A core course needs a semester",
  })
type AddCourseSlotValues = z.infer<typeof addCourseSlotSchema>

interface Props {
  id: string
}

export function CurriculumDetailClient({ id }: Props) {
  const [addTermOpen, setAddTermOpen] = useState(false)
  const [addSlotOpen, setAddSlotOpen] = useState(false)
  const qc = useQueryClient()
  const router = useRouter()
  const { manifest } = useAuthStore()
  const isSuperAdmin = manifest?.scope.is_global ?? false

  const deleteMutation = useMutation({
    mutationFn: async () => {
      const { error, response } = await apiClient.DELETE(`/curricula/${id}` as never)
      if (response && !response.ok) {
        const detail = (error as { detail?: string } | undefined)?.detail
        throw new Error(detail ?? "Failed to delete curriculum")
      }
    },
    onSuccess: () => {
      toast.success("Curriculum deleted")
      qc.invalidateQueries({ queryKey: queryKeys.curricula.all })
      router.push("/curricula")
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const { data: curriculum, isLoading } = useQuery({
    queryKey: queryKeys.curricula.detail(id),
    queryFn: async () => {
      const { data } = await apiClient.GET(`/curricula/${id}` as never)
      return (data as unknown) as Curriculum
    },
  })

  const { data: programs = [] } = useQuery({
    queryKey: queryKeys.programs.all,
    queryFn: async () => {
      const { data } = await apiClient.GET("/programs" as never)
      return ((data as unknown) as Program[]) ?? []
    },
  })
  const programById = Object.fromEntries(programs.map((p) => [p.id, p]))

  const { data: terms = [], isLoading: termsLoading } = useQuery({
    queryKey: queryKeys.curricula.terms(id),
    queryFn: async () => {
      const { data } = await apiClient.GET(`/curricula/${id}/terms` as never)
      return ((data as unknown) as TermDefinition[]) ?? []
    },
  })
  const termById = Object.fromEntries(terms.map((t) => [t.id, t]))
  const sortedTerms = [...terms].sort((a, b) => a.term_number - b.term_number)

  const { data: slots = [], isLoading: slotsLoading } = useQuery({
    queryKey: queryKeys.curricula.courseSlots(id),
    queryFn: async () => {
      const { data } = await apiClient.GET(`/curricula/${id}/course-slots` as never)
      return ((data as unknown) as CourseSlot[]) ?? []
    },
  })

  const { data: allCourses = [] } = useQuery({
    queryKey: queryKeys.courses.all,
    queryFn: async () => {
      const { data } = await apiClient.GET("/courses" as never)
      return ((data as unknown) as Course[]) ?? []
    },
  })
  const courseById = Object.fromEntries(allCourses.map((c) => [c.id, c]))

  // A semester's credit hours come from the courses placed into it — sum them up
  // rather than relying on the (usually unset) `total_credit_hours` field.
  // Electives count through the semester's elective slots, not the pool's courses.
  const creditsByTermId = slots.reduce<Record<string, number>>((acc, slot) => {
    const key = slot.curriculum_term_definition_id
    if (!key || slot.is_elective) return acc
    acc[key] = (acc[key] ?? 0) + (courseById[slot.course_id]?.credits ?? 0)
    return acc
  }, {})

  const slotsByTermId = slots.reduce<Record<string, CourseSlot[]>>((acc, slot) => {
    const key = slot.curriculum_term_definition_id
    if (!key) return acc
    acc[key] = acc[key] ? [...acc[key], slot] : [slot]
    return acc
  }, {})
  const poolSlots = slots
    .filter((slot) => slot.is_elective)
    .sort((a, b) => (courseById[a.course_id]?.code ?? "").localeCompare(courseById[b.course_id]?.code ?? ""))
  const totalElectiveSlots = terms.reduce((n, t) => n + (t.elective_slots ?? 0), 0)

  const termMutation = useMutation({
    mutationFn: async ({ termId, electiveSlots }: { termId: string; electiveSlots: number }) => {
      const { error } = await apiClient.PATCH(`/curricula/${id}/terms/${termId}` as never, {
        body: { elective_slots: electiveSlots },
      } as never) as { error?: unknown }
      if (error) throw new Error("save_failed")
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.curricula.terms(id) }),
    onError: () => toast.error("Failed to update the semester"),
  })

  const moveSlotMutation = useMutation({
    mutationFn: async (slot: CourseSlot) => {
      const { error } = await apiClient.PATCH(`/curricula/${id}/course-slots/${slot.id}` as never, {
        body: { is_elective: true, curriculum_term_definition_id: null },
      } as never) as { error?: unknown }
      if (error) throw new Error("save_failed")
    },
    onSuccess: () => {
      toast.success("Moved to the elective pool")
      qc.invalidateQueries({ queryKey: queryKeys.curricula.courseSlots(id) })
    },
    onError: () => toast.error("Failed to move the course"),
  })

  const termColumns: ColumnDef<TermDefinition>[] = [
    { accessorKey: "term_number", header: "#" },
    { accessorKey: "name", header: "Name" },
    {
      accessorKey: "total_credit_hours",
      header: "Credit Hours",
      cell: ({ row }) => {
        const computed = creditsByTermId[row.original.id] ?? 0
        return computed > 0 ? computed : (row.original.total_credit_hours ?? "—")
      },
    },
    {
      id: "elective_slots",
      header: "Electives",
      cell: ({ row }) => {
        const term = row.original
        const value = term.elective_slots ?? 0
        return (
          <PermissionGate permission="curriculum.update" fallback={<span>{value || "—"}</span>}>
            <Input
              type="number"
              min={0}
              max={10}
              aria-label={`Electives in ${term.name}`}
              title="How many electives students take this semester, from the elective pool"
              className="h-8 w-16"
              defaultValue={value}
              onBlur={(event) => {
                const next = Math.max(0, Math.min(10, Number(event.target.value) || 0))
                if (next !== value) termMutation.mutate({ termId: term.id, electiveSlots: next })
              }}
            />
          </PermissionGate>
        )
      },
    },
  ]

  const slotColumns: ColumnDef<CourseSlot>[] = [
    {
      id: "code",
      header: "Code",
      cell: ({ row }) => courseById[row.original.course_id]?.code ?? "—",
    },
    {
      id: "title",
      header: "Title",
      cell: ({ row }) => courseById[row.original.course_id]?.title ?? "—",
    },
    {
      id: "credits",
      header: "Credits",
      cell: ({ row }) => courseById[row.original.course_id]?.credits ?? "—",
    },
  ]

  // An elective an older curriculum placed in a semester can be moved to the pool.
  const termSlotColumns: ColumnDef<CourseSlot>[] = [
    ...slotColumns,
    {
      id: "kind",
      header: "",
      cell: ({ row }) =>
        row.original.is_elective ? (
          <div className="flex items-center justify-end gap-2">
            <Badge variant="outline" className="text-xs">Elective</Badge>
            <PermissionGate permission="curriculum.update">
              <Button
                variant="ghost"
                size="sm"
                disabled={moveSlotMutation.isPending}
                onClick={() => moveSlotMutation.mutate(row.original)}
              >
                Move to pool
              </Button>
            </PermissionGate>
          </div>
        ) : null,
    },
  ]

  const editForm = useForm<EditValues>({
    resolver: zodResolver(editSchema),
    values: curriculum
      ? {
          name: curriculum.name,
          threshold_co_score_pct: Number(curriculum.threshold_co_score_pct),
          po_target_pct: Number(curriculum.po_target_pct),
        }
      : undefined,
  })

  const editMutation = useMutation({
    mutationFn: async (values: EditValues) => {
      await apiClient.PATCH(`/curricula/${id}` as never, { body: values } as never)
    },
    onSuccess: () => {
      toast.success("Curriculum updated")
      qc.invalidateQueries({ queryKey: queryKeys.curricula.detail(id) })
      qc.invalidateQueries({ queryKey: queryKeys.curricula.all })
    },
    onError: () => toast.error("Failed to update curriculum"),
  })

  const [archiveOpen, setArchiveOpen] = useState(false)

  const archiveMutation = useMutation({
    mutationFn: async () => {
      await apiClient.POST(`/curricula/${id}/archive` as never, {} as never)
    },
    onSuccess: () => {
      toast.success("Curriculum archived")
      qc.invalidateQueries({ queryKey: queryKeys.curricula.detail(id) })
      qc.invalidateQueries({ queryKey: queryKeys.curricula.all })
      setArchiveOpen(false)
    },
    onError: () => toast.error("Failed to archive curriculum"),
  })

  const addTermForm = useForm<AddTermValues>({ resolver: zodResolver(addTermSchema) })

  const addTermMutation = useMutation({
    mutationFn: async (values: AddTermValues) => {
      await apiClient.POST(`/curricula/${id}/terms` as never, {
        body: [{
          term_number: values.term_number,
          name: values.name,
          total_credit_hours: values.total_credit_hours ?? null,
        }],
      } as never)
    },
    onSuccess: () => {
      toast.success("Semester added to curriculum")
      qc.invalidateQueries({ queryKey: queryKeys.curricula.terms(id) })
      setAddTermOpen(false)
      addTermForm.reset()
    },
    onError: () => toast.error("Failed to add semester"),
  })

  const [selTermId, setSelTermId] = useState("")
  const [selCourseId, setSelCourseId] = useState("")
  const [selKind, setSelKind] = useState<"CORE" | "ELECTIVE">("CORE")
  const addSlotForm = useForm<AddCourseSlotValues>({
    resolver: zodResolver(addCourseSlotSchema),
    defaultValues: { kind: "CORE" },
  })

  const addSlotMutation = useMutation({
    mutationFn: async (values: AddCourseSlotValues) => {
      const elective = values.kind === "ELECTIVE"
      const { error } = await apiClient.POST(`/curricula/${id}/course-slots` as never, {
        body: {
          // An elective goes to the elective pool; semesters say how many electives they have.
          curriculum_term_definition_id: elective ? null : values.curriculum_term_definition_id,
          course_id: values.course_id,
          is_elective: elective,
        },
      } as never) as { error?: unknown }
      if (error) throw new Error("save_failed")
    },
    onSuccess: () => {
      toast.success("Course added to curriculum")
      qc.invalidateQueries({ queryKey: queryKeys.curricula.courseSlots(id) })
      setAddSlotOpen(false)
      setSelTermId("")
      setSelCourseId("")
      setSelKind("CORE")
      addSlotForm.reset({ kind: "CORE" })
    },
    onError: () => toast.error("Failed to add course"),
  })

  if (isLoading) {
    return <div className="animate-pulse h-40 bg-muted rounded-md" />
  }

  if (!curriculum) {
    return <p className="text-muted-foreground">Curriculum not found.</p>
  }

  const program = programById[curriculum.program_id]

  return (
    <div className="space-y-6">
      <PageHeader
        title={curriculum.name}
        description={`${program ? programLabel(program) : "—"} — v${curriculum.version_number}`}
        actions={
          <div className="flex items-center gap-3">
            {curriculum.status !== "ARCHIVED" && (
              <PermissionGate permission="curriculum.update">
                <Button variant="outline" size="sm" className="gap-2" onClick={() => setArchiveOpen(true)}>
                  <Archive className="h-4 w-4" />
                  Archive
                </Button>
              </PermissionGate>
            )}
            {isSuperAdmin && (
              <Button
                variant="destructive"
                size="sm"
                disabled={deleteMutation.isPending}
                onClick={() => {
                  if (window.confirm(`Permanently delete "${curriculum.name}"? This cannot be undone.`))
                    deleteMutation.mutate()
                }}
              >
                {deleteMutation.isPending ? <Loader2 className="animate-spin" /> : <Trash2 className="h-4 w-4" />}
                Delete
              </Button>
            )}
          </div>
        }
      />

      <ConfirmDialog
        open={archiveOpen}
        onOpenChange={setArchiveOpen}
        title="Archive Curriculum"
        description="This will mark the curriculum as archived and hide it from the active list. Its batches, semesters, and courses remain intact and this can be reviewed later, but the curriculum can no longer be edited or have courses added. Continue?"
        confirmLabel="Archive"
        variant="destructive"
        loading={archiveMutation.isPending}
        onConfirm={() => archiveMutation.mutate()}
      />

      <div className="grid grid-cols-1 lg:grid-cols-[380px_1fr] gap-6 items-start">
        {/* LEFT — Curriculum details & semester structure */}
        <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Curriculum Details</CardTitle>
          </CardHeader>
          <CardContent className="space-y-6">
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <p className="text-muted-foreground">Program</p>
                <p className="font-medium">{program ? programLabel(program) : "—"}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Effective Year</p>
                <p className="font-medium">{curriculum.effective_year}</p>
              </div>
              <div>
                <p className="text-muted-foreground">Version</p>
                <p className="font-medium">v{curriculum.version_number}</p>
              </div>
              <div>
                <p className="text-muted-foreground">CO threshold</p>
                <p className="font-medium">{Number(curriculum.threshold_co_score_pct)}%</p>
              </div>
              <div>
                <p className="text-muted-foreground">PO target</p>
                <p className="font-medium">{Number(curriculum.po_target_pct)}%</p>
              </div>
            </div>

            <PermissionGate permission="curriculum.update">
              <form
                id="edit-curriculum-form"
                onSubmit={editForm.handleSubmit((v) => editMutation.mutate(v))}
                className="space-y-4 border-t pt-4"
              >
                <p className="text-sm font-medium">Edit Curriculum</p>
                <div className="space-y-2">
                  <Label htmlFor="edit-name">Name</Label>
                  <Input id="edit-name" {...editForm.register("name")} />
                  {editForm.formState.errors.name && (
                    <p className="text-sm text-destructive">
                      {editForm.formState.errors.name.message}
                    </p>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-2">
                    <Label htmlFor="edit-co-threshold">CO threshold (%)</Label>
                    <Input
                      id="edit-co-threshold" type="number" min={0} max={100} step="0.5"
                      {...editForm.register("threshold_co_score_pct", { valueAsNumber: true })}
                    />
                    {editForm.formState.errors.threshold_co_score_pct && (
                      <p className="text-sm text-destructive">
                        {editForm.formState.errors.threshold_co_score_pct.message}
                      </p>
                    )}
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="edit-po-target">PO target (%)</Label>
                    <Input
                      id="edit-po-target" type="number" min={0} max={100} step="0.5"
                      {...editForm.register("po_target_pct", { valueAsNumber: true })}
                    />
                    {editForm.formState.errors.po_target_pct && (
                      <p className="text-sm text-destructive">
                        {editForm.formState.errors.po_target_pct.message}
                      </p>
                    )}
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">
                  A student passes a CO when they score at least the CO threshold. A PO is attained
                  when more than the PO target&apos;s share of students pass it. Changing either
                  updates the attainment and CQI gaps of published sections.
                </p>
                <Button
                  type="submit"
                  form="edit-curriculum-form"
                  disabled={editMutation.isPending}
                >
                  {editMutation.isPending && (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  )}
                  Save Changes
                </Button>
              </form>
            </PermissionGate>
          </CardContent>
        </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle>Semesters</CardTitle>
                <CardDescription>
                  {termsLoading
                    ? "Loading…"
                    : terms.length === 0
                      ? "No semesters defined yet."
                      : `This curriculum has ${terms.length} semester${terms.length === 1 ? "" : "s"} defined.`}
                </CardDescription>
              </div>
              <PermissionGate permission="curriculum.update">
                <Dialog open={addTermOpen} onOpenChange={setAddTermOpen}>
                  <DialogTrigger render={<Button size="sm" />}>
                    <Plus className="h-4 w-4" />
                    Add Semester
                  </DialogTrigger>
                  <DialogContent className="sm:max-w-md">
                    <DialogHeader>
                      <DialogTitle>Add Semester to Curriculum</DialogTitle>
                    </DialogHeader>
                    <form
                      id="add-term-form"
                      onSubmit={addTermForm.handleSubmit((v) => addTermMutation.mutate(v))}
                      className="space-y-4 py-2"
                    >
                      <div className="grid grid-cols-2 gap-4">
                        <div className="space-y-2">
                          <Label htmlFor="term-number">Semester Number</Label>
                          <Input
                            id="term-number"
                            type="number"
                            min={1}
                            max={20}
                            placeholder="e.g. 1"
                            {...addTermForm.register("term_number", { valueAsNumber: true })}
                          />
                          {addTermForm.formState.errors.term_number && (
                            <p className="text-sm text-destructive">
                              {addTermForm.formState.errors.term_number.message}
                            </p>
                          )}
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="term-credit-hours">Total Credit Hours</Label>
                          <Input
                            id="term-credit-hours"
                            type="number"
                            min={0}
                            placeholder="Optional"
                            {...addTermForm.register("total_credit_hours", { valueAsNumber: true })}
                          />
                        </div>
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor="term-name">Name</Label>
                        <Input
                          id="term-name"
                          placeholder="e.g. Semester 1"
                          {...addTermForm.register("name")}
                        />
                        {addTermForm.formState.errors.name && (
                          <p className="text-sm text-destructive">
                            {addTermForm.formState.errors.name.message}
                          </p>
                        )}
                      </div>
                    </form>
                    <DialogFooter>
                      <Button
                        variant="outline"
                        onClick={() => setAddTermOpen(false)}
                        disabled={addTermMutation.isPending}
                      >
                        Cancel
                      </Button>
                      <Button
                        type="submit"
                        form="add-term-form"
                        disabled={addTermMutation.isPending}
                      >
                        {addTermMutation.isPending && (
                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        )}
                        Add Semester
                      </Button>
                    </DialogFooter>
                  </DialogContent>
                </Dialog>
              </PermissionGate>
            </CardHeader>
            <CardContent>
              <DataTable
                columns={termColumns}
                data={sortedTerms}
                loading={termsLoading}
                emptyMessage="No semesters defined for this curriculum yet."
              />
            </CardContent>
          </Card>
        </div>

        {/* RIGHT — Courses */}
        <div className="space-y-6">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle>Courses</CardTitle>
                <CardDescription>
                  {terms.length === 0
                    ? "Add at least one semester above before adding courses."
                    : "Place courses into this curriculum's semesters."}
                </CardDescription>
              </div>
              <PermissionGate permission="curriculum.update">
                <Dialog
                  open={addSlotOpen}
                  onOpenChange={(v) => {
                    setAddSlotOpen(v)
                    if (!v) {
                      setSelTermId("")
                      setSelCourseId("")
                      addSlotForm.reset()
                    }
                  }}
                >
                  <DialogTrigger render={<Button size="sm" disabled={terms.length === 0} />}>
                    <Plus className="h-4 w-4" />
                    Add Course
                  </DialogTrigger>
                  <DialogContent className="sm:max-w-md">
                    <DialogHeader>
                      <DialogTitle>Add Course to Curriculum</DialogTitle>
                    </DialogHeader>
                    <form
                      id="add-course-form"
                      onSubmit={addSlotForm.handleSubmit((v) => addSlotMutation.mutate(v))}
                      className="space-y-4 py-2"
                    >
                      <div className="space-y-2">
                        <Label>Type</Label>
                        <Select
                          value={selKind}
                          onValueChange={(v) => {
                            if (v == null) return
                            const kind = v as "CORE" | "ELECTIVE"
                            setSelKind(kind)
                            addSlotForm.setValue("kind", kind, { shouldValidate: true })
                          }}
                        >
                          <SelectTrigger className="w-full">
                            <SelectValue>
                              {selKind === "ELECTIVE" ? "Elective — goes to the elective pool" : "Core course — in a semester"}
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="CORE">Core course — in a semester</SelectItem>
                            <SelectItem value="ELECTIVE">Elective — goes to the elective pool</SelectItem>
                          </SelectContent>
                        </Select>
                        {selKind === "ELECTIVE" && (
                          <p className="text-xs text-muted-foreground">
                            Electives are listed once, in the pool. Set how many electives each semester has in the
                            Semesters table; a batch is offered electives from the pool in those semesters.
                          </p>
                        )}
                      </div>
                      {selKind === "CORE" && (
                      <div className="space-y-2">
                        <Label>Semester</Label>
                        <Select
                          value={selTermId}
                          onValueChange={(v) => { if (v == null) return; setSelTermId(v as string); addSlotForm.setValue("curriculum_term_definition_id", v as string, { shouldValidate: true }) }}
                        >
                          <SelectTrigger className="w-full">
                            <SelectValue placeholder="Select semester">
                              {selTermId && termById[selTermId] ? `${termById[selTermId].term_number}. ${termById[selTermId].name}` : undefined}
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            {sortedTerms.map((t) => (
                              <SelectItem key={t.id} value={t.id}>
                                {t.term_number}. {t.name}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        {addSlotForm.formState.errors.curriculum_term_definition_id && (
                          <p className="text-sm text-destructive">
                            {addSlotForm.formState.errors.curriculum_term_definition_id.message}
                          </p>
                        )}
                      </div>
                      )}
                      <div className="space-y-2">
                        <Label>Course</Label>
                        <Select
                          value={selCourseId}
                          onValueChange={(v) => { if (v == null) return; setSelCourseId(v as string); addSlotForm.setValue("course_id", v as string, { shouldValidate: true }) }}
                        >
                          <SelectTrigger className="w-full">
                            <SelectValue placeholder="Select course">
                              {selCourseId && courseById[selCourseId] ? `${courseById[selCourseId].code} — ${courseById[selCourseId].title} (${courseById[selCourseId].credits} cr)` : undefined}
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            {allCourses.map((c) => (
                              <SelectItem key={c.id} value={c.id}>
                                {c.code} — {c.title} ({c.credits} cr)
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        {addSlotForm.formState.errors.course_id && (
                          <p className="text-sm text-destructive">
                            {addSlotForm.formState.errors.course_id.message}
                          </p>
                        )}
                      </div>

                    </form>
                    <DialogFooter>
                      <Button
                        variant="outline"
                        onClick={() => setAddSlotOpen(false)}
                        disabled={addSlotMutation.isPending}
                      >
                        Cancel
                      </Button>
                      <Button
                        type="submit"
                        form="add-course-form"
                        disabled={addSlotMutation.isPending}
                      >
                        {addSlotMutation.isPending && (
                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        )}
                        Add Course
                      </Button>
                    </DialogFooter>
                  </DialogContent>
                </Dialog>
              </PermissionGate>
            </CardHeader>
            <CardContent className="space-y-4">
              {terms.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  Define at least one semester above — courses are placed into a specific semester
                  when added, which links them to both this curriculum and that semester.
                </p>
              ) : slotsLoading ? (
                <div className="animate-pulse h-32 bg-muted rounded-md" />
              ) : slots.length === 0 ? (
                <p className="text-sm text-muted-foreground">No courses in this curriculum yet.</p>
              ) : (
                <>
                {sortedTerms
                  .filter((term) => (slotsByTermId[term.id] ?? []).length > 0 || (term.elective_slots ?? 0) > 0)
                  .map((term) => {
                    const termSlots = slotsByTermId[term.id] ?? []
                    const coreCount = termSlots.filter((slot) => !slot.is_elective).length
                    const termCredits = creditsByTermId[term.id] ?? 0
                    const electives = term.elective_slots ?? 0
                    const firstElective = sortedTerms
                      .filter((t) => t.term_number < term.term_number)
                      .reduce((n, t) => n + (t.elective_slots ?? 0), 0)
                    return (
                      <Card key={term.id} className="border-muted shadow-none">
                        <CardHeader className="py-3">
                          <div className="flex items-center justify-between gap-4">
                            <CardTitle className="text-sm font-semibold">
                              {term.term_number}. {term.name}
                            </CardTitle>
                            <span className="text-xs text-muted-foreground whitespace-nowrap">
                              {coreCount} course{coreCount === 1 ? "" : "s"}
                              {electives > 0 ? ` + ${electives} elective${electives === 1 ? "" : "s"}` : ""}
                              {termCredits > 0 ? ` · ${termCredits} credit hours` : ""}
                            </span>
                          </div>
                        </CardHeader>
                        <CardContent className="pt-0 space-y-2">
                          {termSlots.length > 0 && <DataTable columns={termSlotColumns} data={termSlots} />}
                          {electives > 0 && (
                            <div className="flex flex-wrap items-center gap-2 rounded-md border border-dashed px-3 py-2 text-sm">
                              {Array.from({ length: electives }, (_, i) => (
                                <Badge key={i} variant="secondary">
                                  Elective {ROMAN[firstElective + i] ?? firstElective + i + 1}
                                </Badge>
                              ))}
                              <span className="text-muted-foreground">chosen from the elective pool</span>
                            </div>
                          )}
                        </CardContent>
                      </Card>
                    )
                  })}
                {poolSlots.length > 0 && (
                  <Card className="border-muted shadow-none">
                    <CardHeader className="py-3">
                      <div className="flex items-center justify-between gap-4">
                        <CardTitle className="text-sm font-semibold">Elective pool</CardTitle>
                        <span className="text-xs text-muted-foreground whitespace-nowrap">
                          {poolSlots.length} elective{poolSlots.length === 1 ? "" : "s"} · students take{" "}
                          {totalElectiveSlots} in total
                        </span>
                      </div>
                      <CardDescription>
                        Offered to a batch in any semester that has elective slots.
                        {poolSlots.some((slot) => slot.curriculum_term_definition_id) &&
                          " Some are still placed in a semester above; move them here with \"Move to pool\"."}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="pt-0">
                      <DataTable
                        columns={slotColumns}
                        data={poolSlots.filter((slot) => !slot.curriculum_term_definition_id)}
                      />
                    </CardContent>
                  </Card>
                )}
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
