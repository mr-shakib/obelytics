import type { Metadata } from "next"
import { StandardsClient } from "./standards-client"

export const metadata: Metadata = { title: "Quality Standards" }

export default function QualityStandardsPage() {
  return <StandardsClient />
}
