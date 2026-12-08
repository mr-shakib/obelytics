import type { Metadata } from "next"
import { IqacDashboardClient } from "./dashboard-client"

export const metadata: Metadata = { title: "Quality Dashboard" }

export default function IqacPage() {
  return <IqacDashboardClient />
}
