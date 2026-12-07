import type { Metadata } from "next"
import { notFound } from "next/navigation"
import { FYDP_GUIDEBOOK_ENABLED } from "@/lib/features"
import { GroupClient } from "./group-client"

export const metadata: Metadata = { title: "FYDP Group" }

export default async function FYDPGroupPage({ params }: PageProps<"/fydp/groups/[id]">) {
  // Hidden while the FYDP runs on another platform (lib/features.ts).
  if (!FYDP_GUIDEBOOK_ENABLED) notFound()
  const { id } = await params
  return <GroupClient groupId={id} />
}
