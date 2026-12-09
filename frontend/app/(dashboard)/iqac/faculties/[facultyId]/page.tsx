import type { Metadata } from "next"
import { FacultyClient } from "./faculty-client"

export const metadata: Metadata = { title: "Faculty" }

interface Props {
  params: Promise<{ facultyId: string }>
}

export default async function FacultyPage({ params }: Props) {
  const { facultyId } = await params
  return <FacultyClient facultyId={facultyId} />
}
