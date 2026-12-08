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
import { iqacKeys } from "@/components/iqac/use-iqac"
import { MEETING_TYPE_LABELS, iqacApi, type MeetingDetail, type MeetingInput, type MeetingType } from "@/lib/api/iqac"

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Editing this meeting; scheduling a new one when absent. */
  meeting?: MeetingDetail
  saving: boolean
  onSave: (input: MeetingInput) => void
}

function today() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

/** Title, type, date, place, agenda and who attends. */
export function MeetingFormDialog({ open, onOpenChange, meeting, saving, onSave }: Props) {
  const { data: people = [] } = useQuery({ queryKey: iqacKeys.people, queryFn: iqacApi.people, enabled: open })
  const [title, setTitle] = useState(meeting?.title ?? "")
  const [type, setType] = useState<MeetingType>(meeting?.meeting_type ?? "IQAC_COMMITTEE")
  const [heldOn, setHeldOn] = useState(meeting?.held_on ?? today())
  const [location, setLocation] = useState(meeting?.location ?? "")
  const [agenda, setAgenda] = useState(meeting?.agenda ?? "")
  const [attendees, setAttendees] = useState<string[]>(meeting?.attendee_list.map((a) => a.id) ?? [])
  const [guests, setGuests] = useState(meeting?.guests ?? "")

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{meeting ? "Edit meeting" : "Schedule a meeting"}</DialogTitle>
          <DialogDescription>
            Attendees can see the meeting before it is finalized; once finalized, everyone with IQAC access can read the minutes.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="mt-title">Title</Label>
            <Input id="mt-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. IQAC committee, 3rd meeting 2026-27" />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Type</Label>
              <Select value={type} onValueChange={(v) => v && setType(v as MeetingType)}>
                <SelectTrigger className="w-full"><SelectValue>{MEETING_TYPE_LABELS[type]}</SelectValue></SelectTrigger>
                <SelectContent>
                  {(Object.keys(MEETING_TYPE_LABELS) as MeetingType[]).map((t) => (
                    <SelectItem key={t} value={t}>{MEETING_TYPE_LABELS[t]}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mt-date">Date</Label>
              <Input id="mt-date" type="date" value={heldOn} onChange={(e) => setHeldOn(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mt-place">Place <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input id="mt-place" value={location} maxLength={200} onChange={(e) => setLocation(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mt-agenda">Agenda <span className="font-normal text-muted-foreground">(one item per line)</span></Label>
            <Textarea id="mt-agenda" rows={4} value={agenda} onChange={(e) => setAgenda(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label>Attendees</Label>
            <MultiCombobox
              options={people.map((p) => ({ value: p.id, label: `${p.name}${p.department_name ? ` · ${p.department_name}` : ""}` }))}
              values={attendees}
              onValuesChange={setAttendees}
              placeholder="Choose people"
              searchPlaceholder="Search by name"
              triggerClassName="w-full"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mt-guests">Other attendees <span className="font-normal text-muted-foreground">(external members, students)</span></Label>
            <Input id="mt-guests" value={guests} onChange={(e) => setGuests(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>Cancel</Button>
          <Button disabled={saving || !title.trim() || !heldOn} onClick={() => onSave({
            title: title.trim(),
            meeting_type: type,
            held_on: heldOn,
            location: location.trim() || null,
            agenda: agenda.trim() || null,
            attendee_user_ids: attendees,
            guests: guests.trim() || null,
          })}>
            {saving && <Loader2 className="animate-spin" />}
            {meeting ? "Save" : "Schedule"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
