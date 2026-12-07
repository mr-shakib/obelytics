"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { MultiCombobox } from "@/components/ui/multi-combobox"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { criterionOptions, iqacKeys, useAllFrameworkDetails, useIqacDepartments } from "@/components/iqac/use-iqac"
import { iqacApi, type Activity, type ActivityInput } from "@/lib/api/iqac"

const NONE = "__none__"

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Editing this activity; creating when absent. */
  activity?: Activity
  defaultDueDate?: string
  saving: boolean
  onSave: (input: ActivityInput) => void
}

/** Title, owner, department, dates and criteria of a work-plan activity. */
export function ActivityFormDialog({ open, onOpenChange, activity, defaultDueDate, saving, onSave }: Props) {
  const { data: departments = [] } = useIqacDepartments()
  const { data: people = [] } = useQuery({ queryKey: iqacKeys.people, queryFn: iqacApi.people, enabled: open })
  const { frameworks } = useAllFrameworkDetails()

  const [title, setTitle] = useState(activity?.title ?? "")
  const [description, setDescription] = useState(activity?.description ?? "")
  const [departmentId, setDepartmentId] = useState(activity?.department_id ?? NONE)
  const [ownerId, setOwnerId] = useState(activity?.owner_user_id ?? NONE)
  const [startDate, setStartDate] = useState(activity?.start_date ?? "")
  const [dueDate, setDueDate] = useState(activity?.due_date ?? defaultDueDate ?? "")
  const [criteria, setCriteria] = useState<string[]>(activity?.criteria.map((c) => c.id) ?? [])
  const [problem, setProblem] = useState<string | null>(null)

  function submit() {
    if (!title.trim()) return setProblem("Give the activity a title")
    if (!dueDate) return setProblem("Set a due date")
    if (startDate && startDate > dueDate) return setProblem("The start date is after the due date")
    setProblem(null)
    onSave({
      title: title.trim(),
      description: description.trim() || null,
      department_id: departmentId === NONE ? null : departmentId,
      owner_user_id: ownerId === NONE ? null : ownerId,
      start_date: startDate || null,
      due_date: dueDate,
      criterion_ids: criteria,
    })
  }

  const owner = people.find((p) => p.id === ownerId)

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{activity ? "Edit activity" : "Add an activity"}</DialogTitle>
          <DialogDescription>
            Who does what by when, and which criteria it helps meet. The owner is told when the
            activity is assigned to them.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="act-title">Activity</Label>
            <Input id="act-title" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Run the graduating-student exit survey" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="act-desc">Details <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea id="act-desc" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Owner</Label>
              <Select value={ownerId} onValueChange={(v) => v && setOwnerId(v as string)}>
                <SelectTrigger className="w-full">
                  <SelectValue>{ownerId === NONE ? "Nobody yet" : owner?.name ?? activity?.owner_name}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE}>Nobody yet</SelectItem>
                  {people.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name}{p.department_name ? ` · ${p.department_name}` : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Department</Label>
              <Select value={departmentId} onValueChange={(v) => v && setDepartmentId(v as string)}>
                <SelectTrigger className="w-full">
                  <SelectValue>
                    {departmentId === NONE ? "Institution-wide" : departments.find((d) => d.id === departmentId)?.name}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE}>Institution-wide</SelectItem>
                  {departments.map((d) => (
                    <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="act-start">Start <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input id="act-start" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="act-due">Due</Label>
              <Input id="act-due" type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label>Criteria it serves</Label>
            <MultiCombobox
              options={criterionOptions(frameworks)}
              values={criteria}
              onValuesChange={setCriteria}
              placeholder="Choose criteria"
              searchPlaceholder="Search criteria, e.g. 10-2 or survey"
              triggerClassName="w-full"
            />
          </div>
          {problem && <p className="text-sm text-destructive">{problem}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>Cancel</Button>
          <Button onClick={submit} disabled={saving}>
            {saving && <Loader2 className="animate-spin" />}
            {activity ? "Save" : "Add activity"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
