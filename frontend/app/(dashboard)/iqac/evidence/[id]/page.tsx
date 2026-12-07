import type { Metadata } from "next"
import { EvidenceDetailClient } from "./evidence-detail-client"

export const metadata: Metadata = { title: "Evidence" }

interface Props {
  params: Promise<{ id: string }>
}

export default async function EvidenceDocumentPage({ params }: Props) {
  const { id } = await params
  return <EvidenceDetailClient id={id} />
}
