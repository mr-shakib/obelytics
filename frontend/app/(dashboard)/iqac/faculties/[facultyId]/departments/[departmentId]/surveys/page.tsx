import type { Metadata } from "next"
import { SurveysClient } from "@/app/(dashboard)/iqac/surveys/surveys-client"

export const metadata: Metadata = { title: "Department surveys" }

export default async function DepartmentSurveysPage({
  params,
}: PageProps<"/iqac/faculties/[facultyId]/departments/[departmentId]/surveys">) {
  const { facultyId, departmentId } = await params
  return <SurveysClient scope={{ departmentId, basePath: `/iqac/faculties/${facultyId}/departments/${departmentId}` }} />
}
