"use client"

import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

/** FYDP courses have twelve course outcomes, CO1–CO12. */
export const FYDP_CO_COUNT = 12

/** Full marks per CO code, as typed ("" for a CO the FYDP doesn't mark). */
export type FydpCoMarksDraft = Record<string, string>

type SavedCoMark = { code: string; max_marks: string | number }

const coNumber = (code: string) => Number(code.replace(/\D/g, "")) || 0

export function emptyFydpCoMarks(): FydpCoMarksDraft {
  return Object.fromEntries(
    Array.from({ length: FYDP_CO_COUNT }, (_, i) => [`CO${i + 1}`, ""]),
  )
}

export function fydpCoMarksFromCourse(saved: SavedCoMark[] | null | undefined): FydpCoMarksDraft {
  const draft = emptyFydpCoMarks()
  for (const item of saved ?? []) draft[item.code] = String(Number(item.max_marks))
  return draft
}

/** What the API takes: the COs that carry marks, in CO order. */
export function fydpCoMarksPayload(draft: FydpCoMarksDraft) {
  return Object.entries(draft)
    .filter(([, value]) => value.trim() !== "")
    .sort(([a], [b]) => coNumber(a) - coNumber(b))
    .map(([code, value]) => ({ code, max_marks: Number(value) }))
}

export function fydpCoMarksTotal(draft: FydpCoMarksDraft) {
  return fydpCoMarksPayload(draft).reduce((sum, item) => sum + (Number.isFinite(item.max_marks) ? item.max_marks : 0), 0)
}

/** Why the marks can't be saved, or null. */
export function fydpCoMarksProblem(draft: FydpCoMarksDraft): string | null {
  const filled = Object.entries(draft).filter(([, value]) => value.trim() !== "")
  if (filled.length === 0) return "Give the full marks of at least one CO"
  const bad = filled
    .filter(([, value]) => {
      const n = Number(value)
      return !Number.isFinite(n) || n <= 0 || n > 1000 || !/^\d+(\.\d{1,2})?$/.test(value.trim())
    })
    .map(([code]) => code)
  if (bad.length) return `Full marks must be a number above 0 with at most two decimals (${bad.join(", ")})`
  return null
}

const formatTotal = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(2))

interface Props {
  value: FydpCoMarksDraft
  onChange: (next: FydpCoMarksDraft) => void
  disabled?: boolean
  idPrefix?: string
}

/** Twelve inputs, one per CO: how many marks each CO carries in the FYDP. */
export function FydpCoMarksEditor({ value, onChange, disabled, idPrefix = "fydp-co" }: Props) {
  const codes = Object.keys(value).sort((a, b) => coNumber(a) - coNumber(b))
  const total = fydpCoMarksTotal(value)
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-3 gap-x-3 gap-y-2 sm:grid-cols-4">
        {codes.map((code) => (
          <div key={code} className="space-y-1">
            <Label htmlFor={`${idPrefix}-${code}`} className="text-xs text-muted-foreground">
              {code}
            </Label>
            <Input
              id={`${idPrefix}-${code}`}
              type="number"
              inputMode="decimal"
              min={0}
              step="0.5"
              placeholder="—"
              disabled={disabled}
              value={value[code]}
              onChange={(e) => onChange({ ...value, [code]: e.target.value })}
              className="h-8"
            />
          </div>
        ))}
      </div>
      <p className="text-xs text-muted-foreground">
        Total: <span className="font-medium text-foreground tabular-nums">{formatTotal(total)}</span> marks.
        Leave a CO empty if the FYDP doesn&apos;t mark it.
      </p>
    </div>
  )
}
