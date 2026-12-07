import type { Metadata } from "next"
import { EvidenceVaultClient } from "./evidence-vault-client"

export const metadata: Metadata = { title: "Evidence Vault" }

export default function EvidenceVaultPage() {
  return <EvidenceVaultClient />
}
