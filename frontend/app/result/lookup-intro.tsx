"use client"

import { useI18n } from "@/lib/i18n"
import { LookupForm } from "./lookup-form"

export function LookupIntro() {
  const { t } = useI18n()
  const tl = t.student.lookup
  return (
    <div className="max-w-2xl py-6">
      <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-2">{tl.eyebrow}</p>
      <h1 className="text-3xl font-bold tracking-tight">{tl.title}</h1>
      <p className="mt-1.5 mb-6 text-muted-foreground max-w-md">{tl.intro}</p>
      <LookupForm autoFocus />
    </div>
  )
}
