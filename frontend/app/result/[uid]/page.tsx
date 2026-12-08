import type { Metadata } from "next"
import { PublicStudentClient } from "./public-student-client"

export const metadata: Metadata = { title: "Student result" }

function decode(value: string) {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

export default async function PublicStudentPage({ params }: { params: Promise<{ uid: string }> }) {
  const { uid } = await params
  return <PublicStudentClient uid={decode(uid)} />
}
