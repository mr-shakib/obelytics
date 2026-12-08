import type { Metadata } from "next"
import { CqiRegisterClient } from "./cqi-register-client"

export const metadata: Metadata = { title: "CQI Register" }

export default function CqiRegisterPage() {
  return <CqiRegisterClient />
}
