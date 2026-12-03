import type { Metadata } from "next"
import { FYDPClient } from "./fydp-client"

export const metadata: Metadata = { title: "FYDP" }

export default function FYDPPage() {
  return <FYDPClient />
}
