import type { Metadata } from "next"
import { MyFYDPClient } from "./my-fydp-client"

export const metadata: Metadata = { title: "My FYDP" }

export default function MyFYDPPage() {
  return <MyFYDPClient />
}
