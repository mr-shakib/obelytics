"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { ArrowRight, Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useI18n } from "@/lib/i18n"

/** Student ID search: opens the student's pages at /result/<id>. */
export function LookupForm({ initial = "", autoFocus = false }: { initial?: string; autoFocus?: boolean }) {
  const { t } = useI18n()
  const tl = t.student.lookup
  const router = useRouter()
  const [uid, setUid] = useState(initial)
  const [pending, setPending] = useState(false)

  function submit(e: React.FormEvent) {
    e.preventDefault()
    const trimmed = uid.trim()
    if (!trimmed) return
    setPending(true)
    router.push(`/result/${encodeURIComponent(trimmed)}`)
  }

  return (
    <div>
      <form className="flex gap-2 max-w-md" onSubmit={submit}>
        <Input
          value={uid}
          onChange={(e) => { setUid(e.target.value); setPending(false) }}
          placeholder={tl.placeholder}
          aria-label={tl.studentId}
          autoFocus={autoFocus}
          className="h-10 font-mono"
        />
        <Button type="submit" disabled={pending || !uid.trim()} className="h-10 px-4">
          {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
          {tl.view}
        </Button>
      </form>
      <p className="mt-2 text-xs text-muted-foreground">{tl.hint}</p>
    </div>
  )
}
