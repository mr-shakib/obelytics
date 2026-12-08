"use client"

import { useEffect, useState } from "react"
import { CheckCircle2, Loader2, ShieldCheck } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { RATING_SCALE, publicSurveyApi, type PublicSurvey } from "@/lib/api/iqac"
import { cn } from "@/lib/utils"

function deviceToken(token: string) {
  const key = `obelytics-survey-device-${token}`
  let value = window.localStorage.getItem(key)
  if (!value) {
    value = typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID().replace(/-/g, "")
      : Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join("")
    window.localStorage.setItem(key, value)
  }
  return value
}

const doneKey = (token: string) => `obelytics-survey-done-${token}`

/** The survey as a respondent sees it: no login, nothing that identifies them is kept. */
export function PublicSurveyClient({ token }: { token: string }) {
  const [survey, setSurvey] = useState<PublicSurvey | null>(null)
  const [state, setState] = useState<"loading" | "missing" | "failed" | "ready" | "done">("loading")
  const [answers, setAnswers] = useState<Record<string, number | string>>({})
  const [sending, setSending] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [missing, setMissing] = useState<string[]>([])

  useEffect(() => {
    let cancelled = false
    const answered = window.localStorage.getItem(doneKey(token))
    const load = answered ? Promise.resolve(null) : publicSurveyApi.get(token)
    load
      .then((s) => {
        if (cancelled) return
        if (!s) return setState("done")
        setSurvey(s)
        setState("ready")
      })
      .catch((e: Error) => { if (!cancelled) setState(e.message === "not-found" ? "missing" : "failed") })
    return () => { cancelled = true }
  }, [token])

  async function submit() {
    if (!survey) return
    const unanswered = survey.questions.filter((q) => q.required && (answers[q.id] === undefined || answers[q.id] === ""))
    setMissing(unanswered.map((q) => q.id))
    if (unanswered.length) {
      setProblem(`Please answer ${unanswered.length === 1 ? "the question" : `the ${unanswered.length} questions`} marked in red.`)
      document.getElementById(`q-${unanswered[0].id}`)?.scrollIntoView({ behavior: "smooth", block: "center" })
      return
    }
    setProblem(null)
    setSending(true)
    try {
      await publicSurveyApi.submit(token, answers, deviceToken(token))
      window.localStorage.setItem(doneKey(token), "1")
      setState("done")
      window.scrollTo({ top: 0 })
    } catch (e) {
      const message = (e as Error).message
      if (message.includes("already answered")) {
        window.localStorage.setItem(doneKey(token), "1")
        setState("done")
      } else {
        setProblem(message)
      }
    } finally {
      setSending(false)
    }
  }

  const set = (id: string, value: number | string) => {
    setAnswers((a) => ({ ...a, [id]: value }))
    setMissing((m) => m.filter((x) => x !== id))
  }

  return (
    <main className="min-h-screen bg-muted/30 px-4 py-8 sm:py-12">
      <div className="mx-auto max-w-2xl space-y-6">
        {state === "loading" && <div className="h-64 animate-pulse rounded-xl bg-muted" />}
        {state === "missing" && (
          <div className="rounded-xl border bg-card p-8 text-center">
            <h1 className="text-xl font-semibold">Survey not found</h1>
            <p className="mt-2 text-muted-foreground">Check the link, or ask whoever shared it for a new one.</p>
          </div>
        )}
        {state === "failed" && (
          <div className="rounded-xl border bg-card p-8 text-center">
            <h1 className="text-xl font-semibold">Something went wrong</h1>
            <p className="mt-2 text-muted-foreground">The survey couldn&apos;t be loaded. Please try again in a moment.</p>
          </div>
        )}
        {state === "done" && (
          <div className="rounded-xl border bg-card p-8 text-center">
            <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
            <h1 className="mt-3 text-xl font-semibold">Thank you</h1>
            <p className="mt-2 text-muted-foreground">Your answers have been recorded. They are anonymous and help the university improve.</p>
          </div>
        )}
        {state === "ready" && survey && (
          <>
            <header className="space-y-2 rounded-xl border bg-card p-6">
              <p className="text-sm text-muted-foreground">{survey.organization}</p>
              <h1 className="text-2xl font-semibold tracking-tight">{survey.title}</h1>
              {survey.description && <p className="text-muted-foreground">{survey.description}</p>}
              <p className="flex items-center gap-2 pt-1 text-sm text-muted-foreground">
                <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" />
                Anonymous: your name, email and IP address are not recorded.
              </p>
            </header>
            {!survey.open ? (
              <div className="rounded-xl border bg-card p-8 text-center">
                <h2 className="text-lg font-semibold">This survey is closed</h2>
                <p className="mt-2 text-muted-foreground">It is no longer taking responses. Thank you for your interest.</p>
              </div>
            ) : (
              <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit() }}>
                {survey.questions.map((q, i) => (
                  <fieldset key={q.id} id={`q-${q.id}`}
                    className={cn("space-y-3 rounded-xl border bg-card p-5", missing.includes(q.id) && "border-red-400 ring-1 ring-red-400")}>
                    <legend className="sr-only">{q.text}</legend>
                    <p className="font-medium" aria-hidden>
                      <span className="mr-1 text-muted-foreground">{i + 1}.</span> {q.text}
                      {!q.required && <span className="font-normal text-muted-foreground"> (optional)</span>}
                    </p>
                    {q.kind === "RATING" && (
                      <div className="grid grid-cols-5 gap-1.5" role="radiogroup" aria-label={q.text}>
                        {RATING_SCALE.map((label, n) => {
                          const value = n + 1
                          const chosen = answers[q.id] === value
                          return (
                            <button key={value} type="button" role="radio" aria-checked={chosen} onClick={() => set(q.id, value)}
                              className={cn(
                                "flex min-h-16 flex-col items-center justify-center gap-0.5 rounded-lg border px-1 py-2 text-center transition-colors",
                                chosen ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                              )}>
                              <span className="text-lg font-semibold">{value}</span>
                              <span className={cn("text-[11px] leading-tight", chosen ? "" : "text-muted-foreground")}>{label}</span>
                            </button>
                          )
                        })}
                      </div>
                    )}
                    {q.kind === "CHOICE" && (
                      <div className="space-y-1.5" role="radiogroup" aria-label={q.text}>
                        {q.options.map((option) => (
                          <label key={option} className={cn(
                            "flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 transition-colors",
                            answers[q.id] === option ? "border-primary bg-primary/5" : "hover:bg-muted",
                          )}>
                            <input type="radio" name={q.id} className="h-4 w-4 accent-primary" checked={answers[q.id] === option}
                              onChange={() => set(q.id, option)} />
                            {option}
                          </label>
                        ))}
                      </div>
                    )}
                    {q.kind === "TEXT" && (
                      <Textarea rows={3} maxLength={2000} value={(answers[q.id] as string) ?? ""}
                        onChange={(e) => set(q.id, e.target.value)} placeholder="Your answer" />
                    )}
                  </fieldset>
                ))}
                {problem && <p className="text-sm text-destructive" role="alert">{problem}</p>}
                <Button type="submit" size="lg" className="w-full" disabled={sending}>
                  {sending && <Loader2 className="animate-spin" />}
                  Send my answers
                </Button>
              </form>
            )}
          </>
        )}
        <p className="text-center text-xs text-muted-foreground">Collected by the Internal Quality Assurance Cell with Obelytics</p>
      </div>
    </main>
  )
}
