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
import {
  CQI_SOURCE_LABELS, iqacApi, type CqiItem, type CqiItemInput, type CqiSource, type PoGapRef,
} from "@/lib/api/iqac"

const NONE = "__none__"
/** Sources a person picks; gap and meeting items are raised from the gap or the meeting. */
const PICKABLE: CqiSource[] = ["AUDIT", "SURVEY", "EXTERNAL_REVIEW", "OTHER"]

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Editing this item; raising a new one when absent. */
  item?: CqiItem
  /** Raising an item about this PO attainment gap. */
  gap?: PoGapRef
  /** Recording a meeting decision. */
  decision?: boolean
  /** Starting values, e.g. from a survey question that scored low. */
  preset?: { title: string; description?: string; source: CqiSource }
  saving: boolean
  onSave: (input: CqiItemInput) => void
}

export function gapTitle(gap: PoGapRef) {
  return `${gap.po_code} below target in ${gap.program_name}, ${gap.term_name}`
}

/** What needs improving, who owns it and which criteria it touches. */
export function CqiItemFormDialog({ open, onOpenChange, item, gap, decision, preset, saving, onSave }: Props) {
  const { data: departments = [] } = useIqacDepartments()
  const { data: people = [] } = useQuery({ queryKey: iqacKeys.people, queryFn: iqacApi.people, enabled: open })
  const { frameworks } = useAllFrameworkDetails()

  const [title, setTitle] = useState(item?.title ?? (gap ? gapTitle(gap) : preset?.title ?? ""))
  const [description, setDescription] = useState(
    item?.description
      ?? (gap ? `Attainment ${gap.attainment_pct}% against a target of ${gap.threshold_pct}%.` : preset?.description ?? ""),
  )
  const [source, setSource] = useState<CqiSource>(item?.source ?? preset?.source ?? "AUDIT")
  const [departmentId, setDepartmentId] = useState(item?.department_id ?? NONE)
  const [ownerId, setOwnerId] = useState(item?.owner_user_id ?? NONE)
  const [dueDate, setDueDate] = useState(item?.due_date ?? "")
  const [criteria, setCriteria] = useState<string[]>(item?.criteria.map((c) => c.id) ?? [])
  const [problem, setProblem] = useState<string | null>(null)

  const fixedSource = !!item || !!gap || !!decision

  function submit() {
    if (!title.trim()) return setProblem("Say what needs improving")
    setProblem(null)
    onSave({
      title: title.trim(),
      description: description.trim() || null,
      ...(fixedSource ? {} : { source }),
      ...(gap ? { po_gap_id: gap.id } : {}),
      department_id: departmentId === NONE ? null : departmentId,
      owner_user_id: ownerId === NONE ? null : ownerId,
      due_date: dueDate || null,
      criterion_ids: criteria,
    })
  }

  const owner = people.find((p) => p.id === ownerId)
  const heading = item ? `Edit ${item.ref}` : decision ? "Record a decision" : "Raise an improvement item"

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{heading}</DialogTitle>
          <DialogDescription>
            {decision
              ? "Each decision that needs action goes on the CQI register, linked to this meeting."
              : "The owner finds the root cause, plans the action and attaches the evidence; the IQAC then checks whether it worked."}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {gap && (
            <div className="rounded-lg border bg-muted/40 p-3 text-sm">
              <p className="font-medium">{gap.program_name} · {gap.term_name} · {gap.po_code}</p>
              {gap.po_title && <p className="text-muted-foreground">{gap.po_title}</p>}
              <p className="mt-1 tabular-nums">
                {gap.attainment_pct}% attained, target {gap.threshold_pct}%
              </p>
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="cqi-title">{decision ? "Decision" : "What needs improving"}</Label>
            <Input id="cqi-title" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)}
              placeholder={decision ? "e.g. Audit every course file in week 12" : "e.g. Course files incomplete in two departments"} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cqi-desc">Details <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea id="cqi-desc" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {!fixedSource && (
              <div className="space-y-1.5">
                <Label>Found through</Label>
                <Select value={source} onValueChange={(v) => v && setSource(v as CqiSource)}>
                  <SelectTrigger className="w-full"><SelectValue>{CQI_SOURCE_LABELS[source]}</SelectValue></SelectTrigger>
                  <SelectContent>
                    {PICKABLE.map((s) => <SelectItem key={s} value={s}>{CQI_SOURCE_LABELS[s]}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            )}
            <div className="space-y-1.5">
              <Label>Owner</Label>
              <Select value={ownerId} onValueChange={(v) => v && setOwnerId(v as string)}>
                <SelectTrigger className="w-full">
                  <SelectValue>{ownerId === NONE ? "Nobody yet" : owner?.name ?? item?.owner_name}</SelectValue>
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
                  {departments.map((d) => <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cqi-due">Due <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input id="cqi-due" type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label>Criteria it affects</Label>
            <MultiCombobox
              options={criterionOptions(frameworks)}
              values={criteria}
              onValuesChange={setCriteria}
              placeholder="Choose criteria"
              searchPlaceholder="Search criteria, e.g. 10-3 or improvement"
              triggerClassName="w-full"
            />
          </div>
          {problem && <p className="text-sm text-destructive">{problem}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>Cancel</Button>
          <Button onClick={submit} disabled={saving}>
            {saving && <Loader2 className="animate-spin" />}
            {item ? "Save" : decision ? "Add decision" : "Raise item"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
