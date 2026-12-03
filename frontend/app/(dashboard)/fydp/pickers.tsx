"use client"

import { useEffect, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Search } from "lucide-react"

import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { cn } from "@/lib/utils"

import { fydpApi, type PersonRef, type StudentRef } from "./api"

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

export function StaffSearch({
  onPick,
  exclude = [],
  placeholder = "Search staff by name, email or ID",
}: {
  onPick: (person: PersonRef) => void
  exclude?: string[]
  placeholder?: string
}) {
  const [q, setQ] = useState("")
  const debounced = useDebounced(q)
  const { data = [], isFetching } = useQuery({
    queryKey: ["fydp", "lookup", "staff", debounced],
    queryFn: () => fydpApi.lookupStaff(debounced),
    enabled: debounced.trim().length >= 2,
  })
  const results = data.filter((p) => !exclude.includes(p.id))
  return (
    <div className="space-y-1">
      <div className="relative">
        <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
        <Input className="pl-8" value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} />
      </div>
      {debounced.trim().length >= 2 && (
        <div className="max-h-44 overflow-y-auto rounded-md border">
          {results.length === 0 ? (
            <p className="p-2 text-xs text-muted-foreground">{isFetching ? "Searching…" : "No match."}</p>
          ) : (
            results.map((p) => (
              <button
                key={p.id}
                type="button"
                className="flex w-full flex-col items-start px-3 py-1.5 text-left text-sm hover:bg-muted"
                onClick={() => { onPick(p); setQ("") }}
              >
                <span>{p.full_name ?? p.email}</span>
                <span className="text-xs text-muted-foreground">
                  {[p.designation, p.email].filter(Boolean).join(" · ")}
                </span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  )
}

export function StudentSearch({
  onPick,
  programId,
  exclude = [],
}: {
  onPick: (student: StudentRef) => void
  programId?: string | null
  exclude?: string[]
}) {
  const [q, setQ] = useState("")
  const debounced = useDebounced(q)
  const { data = [], isFetching } = useQuery({
    queryKey: ["fydp", "lookup", "students", debounced, programId ?? ""],
    queryFn: () => fydpApi.lookupStudents(debounced, programId),
    enabled: debounced.trim().length >= 2,
  })
  const results = data.filter((s) => !exclude.includes(s.id))
  return (
    <div className="space-y-1">
      <div className="relative">
        <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
        <Input className="pl-8" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search students by ID or name" />
      </div>
      {debounced.trim().length >= 2 && (
        <div className="max-h-44 overflow-y-auto rounded-md border">
          {results.length === 0 ? (
            <p className="p-2 text-xs text-muted-foreground">{isFetching ? "Searching…" : "No match."}</p>
          ) : (
            results.map((s) => (
              <button
                key={s.id}
                type="button"
                disabled={!!s.in_group_code}
                className={cn(
                  "flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-sm",
                  s.in_group_code ? "cursor-not-allowed opacity-50" : "hover:bg-muted",
                )}
                onClick={() => { onPick(s); setQ("") }}
              >
                <span>{s.student_id_number} · {s.full_name}</span>
                {s.in_group_code && <span className="text-xs">in {s.in_group_code}</span>}
              </button>
            ))
          )}
        </div>
      )}
    </div>
  )
}

export function TermSelect({
  value,
  onChange,
  placeholder = "Select term",
  className,
}: {
  value: string | null
  onChange: (id: string | null) => void
  placeholder?: string
  className?: string
}) {
  const { data: terms = [] } = useQuery({ queryKey: ["fydp", "lookup", "terms"], queryFn: fydpApi.terms })
  return (
    <Select value={value ?? ""} onValueChange={(v) => onChange((v as string) || null)}>
      <SelectTrigger className={cn("w-full", className)}>
        <SelectValue placeholder={placeholder}>
          {(v: string) => (v ? (terms.find((t) => t.id === v)?.name ?? "…") : placeholder)}
        </SelectValue>
      </SelectTrigger>
      <SelectContent>
        {terms.map((t) => (
          <SelectItem key={t.id} value={t.id}>{t.name}{t.status === "ACTIVE" ? " (active)" : ""}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
