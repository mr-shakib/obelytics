import type { Metadata } from "next"
import { CqiClient } from "./cqi-client"

export const metadata: Metadata = { title: "Continuous Improvement" }

export default function CqiPage() {
  return <CqiClient />
}
