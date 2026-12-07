import type { Metadata } from "next"
import { FydpMarksClient } from "./fydp-marks-client"

export const metadata: Metadata = { title: "FYDP Marks" }

export default function FydpMarksPage() {
  return <FydpMarksClient />
}
