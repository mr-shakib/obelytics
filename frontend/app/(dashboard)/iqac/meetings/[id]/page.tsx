import type { Metadata } from "next"
import { MeetingDetailClient } from "./meeting-detail-client"

export const metadata: Metadata = { title: "IQAC Meeting" }

interface Props {
  params: Promise<{ id: string }>
}

export default async function MeetingPage({ params }: Props) {
  const { id } = await params
  return <MeetingDetailClient id={id} />
}
