import type { Metadata } from "next"
import { CqiRegisterClient } from "@/app/(dashboard)/iqac/cqi/cqi-register-client"

export const metadata: Metadata = { title: "Department CQI register" }

/** `?item=<id>` opens that item's panel. */
export default async function DepartmentCqiPage({
  params,
  searchParams,
}: PageProps<"/iqac/faculties/[facultyId]/departments/[departmentId]/cqi">) {
  const { facultyId, departmentId } = await params
  const { item } = await searchParams
  return (
    <CqiRegisterClient
      initialItem={typeof item === "string" ? item : null}
      scope={{ departmentId, basePath: `/iqac/faculties/${facultyId}/departments/${departmentId}` }}
    />
  )
}
