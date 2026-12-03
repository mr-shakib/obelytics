import type { Metadata } from "next"
import { GroupClient } from "./group-client"

export const metadata: Metadata = { title: "FYDP Group" }

export default async function FYDPGroupPage({ params }: PageProps<"/fydp/groups/[id]">) {
  const { id } = await params
  return <GroupClient groupId={id} />
}
