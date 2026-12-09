import type { Metadata } from "next"
import { EvidenceVaultClient } from "@/app/(dashboard)/iqac/evidence/evidence-vault-client"

export const metadata: Metadata = { title: "Department evidence" }

export default async function DepartmentEvidencePage({
  params,
}: PageProps<"/iqac/faculties/[facultyId]/departments/[departmentId]/evidence">) {
  const { facultyId, departmentId } = await params
  return <EvidenceVaultClient scope={{ departmentId, basePath: `/iqac/faculties/${facultyId}/departments/${departmentId}` }} />
}
