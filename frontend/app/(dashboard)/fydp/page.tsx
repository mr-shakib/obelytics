import type { Metadata } from "next"
import { notFound } from "next/navigation"
import { FYDP_GUIDEBOOK_ENABLED } from "@/lib/features"
import { FYDPClient } from "./fydp-client"

export const metadata: Metadata = { title: "FYDP" }

export default function FYDPPage() {
  // Hidden while the FYDP runs on another platform (lib/features.ts).
  if (!FYDP_GUIDEBOOK_ENABLED) notFound()
  return <FYDPClient />
}
