import type { Metadata } from "next"
import { PlanClient } from "./plan-client"

export const metadata: Metadata = { title: "Work Plan" }

interface Props {
  searchParams: Promise<{ plan?: string; activity?: string }>
}

/** `?plan=<id>&activity=<id>` opens that plan with the activity's panel open. */
export default async function WorkPlanPage({ searchParams }: Props) {
  const { plan, activity } = await searchParams
  return <PlanClient initialPlan={plan ?? null} initialActivity={activity ?? null} />
}
