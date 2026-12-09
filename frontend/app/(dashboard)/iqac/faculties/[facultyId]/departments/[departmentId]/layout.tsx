import { DepartmentShell } from "./department-shell"

/** Every section of a department's IQAC page shares its header and section cards. */
export default async function DepartmentLayout({
  params,
  children,
}: LayoutProps<"/iqac/faculties/[facultyId]/departments/[departmentId]">) {
  const { facultyId, departmentId } = await params
  return <DepartmentShell facultyId={facultyId} departmentId={departmentId}>{children}</DepartmentShell>
}
