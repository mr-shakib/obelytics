import type { Metadata } from "next"
import { DepartmentClient, type BodyTab } from "./department-client"

export const metadata: Metadata = { title: "Department quality standards" }

interface Props {
  params: Promise<{ facultyId: string; departmentId: string }>
  searchParams: Promise<{ tab?: string }>
}

export default async function DepartmentPage({ params, searchParams }: Props) {
  const { departmentId } = await params
  const { tab } = await searchParams
  const initialTab: BodyTab = tab === "bac" ? "bac" : "baete"
  return <DepartmentClient departmentId={departmentId} initialTab={initialTab} />
}
