import type { Metadata } from "next"
import { notFound } from "next/navigation"
import { FYDP_GUIDEBOOK_ENABLED } from "@/lib/features"
import { MyFYDPClient } from "./my-fydp-client"

export const metadata: Metadata = { title: "My FYDP" }

export default function MyFYDPPage() {
  // Hidden while the FYDP runs on another platform (lib/features.ts).
  if (!FYDP_GUIDEBOOK_ENABLED) notFound()
  return <MyFYDPClient />
}
