import type { Metadata } from "next"
import { IntegrityClient } from "./integrity-client"

export const metadata: Metadata = { title: "Assessment Integrity" }

export default async function IntegrityPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>
}) {
  // ?section=<id> opens that section, e.g. from a gap on the CQI page.
  const { section } = await searchParams
  return <IntegrityClient initialSectionId={typeof section === "string" ? section : null} />
}
