import type { Metadata } from "next"
import { SurveysClient } from "./surveys-client"

export const metadata: Metadata = { title: "Surveys" }

export default function SurveysPage() {
  return <SurveysClient />
}
