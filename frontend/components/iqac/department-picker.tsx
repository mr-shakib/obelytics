"use client"

import { useMemo, useState } from "react"
import { Building2, Check, ChevronsUpDown, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useIqacDepartments } from "@/components/iqac/use-iqac"
import type { Department } from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

type Group = { key: string; name: string; short: string | null; departments: Department[] }

function groupByFaculty(departments: Department[]): Group[] {
  const groups = new Map<string, Group>()
  for (const d of departments) {
    const key = d.faculty_id ?? "none"
    if (!groups.has(key)) {
      groups.set(key, {
        key,
        name: d.faculty_name ?? "Departments without a faculty",
        short: d.faculty_short_name,
        departments: [],
      })
    }
    groups.get(key)!.departments.push(d)
  }
  // The API lists faculties in order, departments without one last.
  return [...groups.values()]
}

function Choice({
  selected,
  onClick,
  children,
  className,
}: {
  selected: boolean
  onClick: () => void
  children: React.ReactNode
  className?: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className={cn(
        "flex w-full items-center gap-3 rounded-xl border bg-card p-3 text-left text-sm transition-colors",
        "hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        selected && "border-foreground ring-1 ring-foreground",
        className,
      )}
    >
      {children}
      {selected && <Check className="ml-auto h-4 w-4 shrink-0" />}
    </button>
  )
}

/**
 * Choose a department from cards grouped by faculty, or the "all" choice (`allValue`:
 * "Whole institution", "Every department", "Institution-wide"…). A drop-in for a
 * department Select: the same string value and setter.
 */
export function DepartmentPicker({
  value,
  onChange,
  allValue,
  allLabel,
  className,
  id,
}: {
  value: string
  onChange: (value: string) => void
  allValue: string
  allLabel: string
  className?: string
  id?: string
}) {
  const { data: departments = [] } = useIqacDepartments()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")

  const current = departments.find((d) => d.id === value)
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase()
    const matching = q
      ? departments.filter((d) =>
          [d.name, d.short_name, d.faculty_name ?? "", d.faculty_short_name ?? ""].some((t) => t.toLowerCase().includes(q)),
        )
      : departments
    return groupByFaculty(matching)
  }, [departments, query])

  const choose = (v: string) => {
    onChange(v)
    setOpen(false)
    setQuery("")
  }

  return (
    // One wrapper, so the dialog's hidden element doesn't take a parent's spacing.
    <div className="contents">
      <Button
        id={id}
        type="button"
        variant="outline"
        onClick={() => setOpen(true)}
        className={cn("w-56 justify-between font-normal", className)}
        aria-haspopup="dialog"
      >
        <span className="flex min-w-0 items-center gap-2">
          {current ? (
            <>
              <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                {current.short_name}
              </span>
              <span className="truncate">{current.name}</span>
            </>
          ) : (
            <span className="truncate">{allLabel}</span>
          )}
        </span>
        <ChevronsUpDown className="shrink-0 opacity-50" />
      </Button>

      <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (!o) setQuery("") }}>
        <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-4xl">
          <DialogHeader>
            <DialogTitle>Choose a department</DialogTitle>
            <DialogDescription>Departments are grouped by faculty.</DialogDescription>
          </DialogHeader>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search departments or faculties"
              className="pl-8"
              aria-label="Search departments"
            />
          </div>
          <div className="-mx-1 min-h-0 flex-1 space-y-5 overflow-y-auto px-1 pb-1">
            {!query && (
              <Choice selected={value === allValue} onClick={() => choose(allValue)}>
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                  <Building2 className="h-4 w-4" />
                </span>
                <span className="font-medium">{allLabel}</span>
              </Choice>
            )}
            {groups.map((g) => (
              <section key={g.key} className="space-y-2">
                <h3 className="flex items-baseline gap-2 text-sm font-semibold">
                  {g.name}
                  {g.short && <span className="text-xs font-normal text-muted-foreground">{g.short}</span>}
                  <span className="text-xs font-normal text-muted-foreground">
                    · {g.departments.length} department{g.departments.length === 1 ? "" : "s"}
                  </span>
                </h3>
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {g.departments.map((d) => (
                    <Choice key={d.id} selected={d.id === value} onClick={() => choose(d.id)}>
                      <span className="flex h-8 min-w-8 shrink-0 items-center justify-center rounded-lg bg-muted px-1.5 font-mono text-[11px] font-medium text-muted-foreground">
                        {d.short_name}
                      </span>
                      <span className="min-w-0 leading-snug">{d.name}</span>
                    </Choice>
                  ))}
                </div>
              </section>
            ))}
            {groups.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">No department matches.</p>}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
