import type { Metadata } from "next"
import { LookupIntro } from "./lookup-intro"

export const metadata: Metadata = { title: "Check your result" }

export default function PublicResultPage() {
  return <LookupIntro />
}
