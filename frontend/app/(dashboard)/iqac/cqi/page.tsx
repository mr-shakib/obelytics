import type { Metadata } from "next"
import { CqiRegisterClient } from "./cqi-register-client"

export const metadata: Metadata = { title: "CQI Register" }

interface Props {
  searchParams: Promise<{ item?: string }>
}

/** `?item=<id>` opens that item's panel. */
export default async function CqiRegisterPage({ searchParams }: Props) {
  const { item } = await searchParams
  return <CqiRegisterClient initialItem={item ?? null} />
}
