import type { Metadata } from "next"
import { PlanClient } from "./plan-client"

export const metadata: Metadata = { title: "Work Plan" }

export default function WorkPlanPage() {
  return <PlanClient />
}
