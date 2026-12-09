"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Archive, Loader2, Pencil, Plus } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { usePermission } from "@/hooks/use-permission"
import { apiClient } from "@/lib/api/client"
import { queryKeys } from "@/lib/query-keys"

export type Faculty = {
  id: string
  name: string
  short_name: string
  description: string | null
  department_count: number
}

/** In a faculty picker: the department belongs to no faculty. */
export const NO_FACULTY = "__none__"

/** The API client shows and throws errors itself; this only unwraps the data. */
async function call<T>(promise: Promise<{ data?: unknown }>): Promise<T> {
  const { data } = await promise
  return data as T
}

export function useFaculties() {
  return useQuery({
    queryKey: queryKeys.faculties.all,
    queryFn: () => call<Faculty[]>(apiClient.GET("/faculties" as never) as never),
  })
}

/** Choose a department's faculty, or none. */
export function FacultySelect({
  value,
  onChange,
  id,
}: {
  value: string
  onChange: (value: string) => void
  id?: string
}) {
  const { data: faculties = [] } = useFaculties()
  const label = value === NO_FACULTY ? "No faculty" : faculties.find((f) => f.id === value)?.name
  return (
    <Select value={value} onValueChange={(v) => v && onChange(v as string)}>
      <SelectTrigger id={id} className="w-full">
        <SelectValue>{label ?? "No faculty"}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={NO_FACULTY}>No faculty</SelectItem>
        {faculties.map((f) => (
          <SelectItem key={f.id} value={f.id}>{f.name}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

function FacultyDialog({
  faculty,
  open,
  onOpenChange,
}: {
  faculty: Faculty | null
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const qc = useQueryClient()
  const [name, setName] = useState(faculty?.name ?? "")
  const [shortName, setShortName] = useState(faculty?.short_name ?? "")
  const [description, setDescription] = useState(faculty?.description ?? "")
  const save = useMutation({
    mutationFn: () => {
      const body = { name: name.trim(), short_name: shortName.trim(), description: description.trim() || null }
      return call<Faculty>(
        (faculty
          ? apiClient.PATCH(`/faculties/${faculty.id}` as never, { body } as never)
          : apiClient.POST("/faculties" as never, { body } as never)) as never,
      )
    },
    onSuccess: () => {
      toast.success(faculty ? "Faculty updated" : "Faculty created")
      qc.invalidateQueries({ queryKey: queryKeys.faculties.all })
      qc.invalidateQueries({ queryKey: ["iqac"] })
      onOpenChange(false)
    },
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{faculty ? "Edit faculty" : "New faculty"}</DialogTitle>
        </DialogHeader>
        <form
          id="faculty-form"
          className="space-y-4 py-2"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate()
          }}
        >
          <div className="space-y-2">
            <Label htmlFor="faculty-name">Name</Label>
            <Input id="faculty-name" value={name} onChange={(e) => setName(e.target.value)}
              placeholder="Faculty of Engineering" required />
          </div>
          <div className="space-y-2">
            <Label htmlFor="faculty-short">Short name</Label>
            <Input id="faculty-short" value={shortName} onChange={(e) => setShortName(e.target.value)}
              placeholder="FE" maxLength={30} required />
          </div>
          <div className="space-y-2">
            <Label htmlFor="faculty-description">Description</Label>
            <Textarea id="faculty-description" rows={2} value={description}
              onChange={(e) => setDescription(e.target.value)} placeholder="Optional" />
          </div>
        </form>
        <DialogFooter showCloseButton>
          <Button type="submit" form="faculty-form" disabled={save.isPending || !name.trim() || !shortName.trim()}>
            {save.isPending && <Loader2 className="animate-spin" />}
            {faculty ? "Save" : "Create"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The organization's faculties, which group its departments; editable by those who manage departments. */
export function FacultiesPanel() {
  const qc = useQueryClient()
  const canEdit = usePermission("department.create")
  const { data: faculties = [], isLoading } = useFaculties()
  const [editing, setEditing] = useState<Faculty | null>(null)
  const [dialogOpen, setDialogOpen] = useState(false)
  const archive = useMutation({
    mutationFn: (f: Faculty) => call<Faculty>(apiClient.POST(`/faculties/${f.id}/archive` as never) as never),
    onSuccess: () => {
      toast.success("Faculty archived")
      qc.invalidateQueries({ queryKey: queryKeys.faculties.all })
      qc.invalidateQueries({ queryKey: ["iqac"] })
    },
  })

  const openDialog = (f: Faculty | null) => {
    setEditing(f)
    setDialogOpen(true)
  }

  return (
    <Card className="mb-6">
      <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0 pb-3">
        <div>
          <CardTitle className="text-base">Faculties</CardTitle>
          <p className="text-xs text-muted-foreground">
            Faculties group departments. Choose a department&apos;s faculty when you create or edit it.
          </p>
        </div>
        {canEdit && (
          <Button size="sm" variant="outline" onClick={() => openDialog(null)}>
            <Plus /> New faculty
          </Button>
        )}
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="h-10 animate-pulse rounded-lg bg-muted" />
        ) : faculties.length === 0 ? (
          <p className="text-sm text-muted-foreground">No faculties yet.</p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {faculties.map((f) => (
              <li key={f.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <span className="w-16 shrink-0 font-mono text-xs text-muted-foreground">{f.short_name}</span>
                <span className="min-w-0 flex-1 truncate">{f.name}</span>
                <span className="shrink-0 text-xs text-muted-foreground">
                  {f.department_count} department{f.department_count === 1 ? "" : "s"}
                </span>
                {canEdit && (
                  <span className="flex shrink-0 gap-1">
                    <Button size="icon-sm" variant="ghost" aria-label={`Edit ${f.name}`} onClick={() => openDialog(f)}>
                      <Pencil />
                    </Button>
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Archive ${f.name}`}
                      title={f.department_count ? "Move its departments to another faculty first" : "Archive"}
                      disabled={f.department_count > 0 || archive.isPending}
                      onClick={() => archive.mutate(f)}
                    >
                      <Archive />
                    </Button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
      {dialogOpen && (
        <FacultyDialog key={editing?.id ?? "new"} faculty={editing} open={dialogOpen} onOpenChange={setDialogOpen} />
      )}
    </Card>
  )
}
