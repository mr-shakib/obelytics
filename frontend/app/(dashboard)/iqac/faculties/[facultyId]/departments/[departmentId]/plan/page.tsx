import type { Metadata } from "next"
import { PlanClient } from "@/app/(dashboard)/iqac/plan/plan-client"

export const metadata: Metadata = { title: "Department work plan" }

/** `?plan=<id>&activity=<id>` opens that plan and that activity's panel. */
export default async function DepartmentPlanPage({
  params,
  searchParams,
}: PageProps<"/iqac/faculties/[facultyId]/departments/[departmentId]/plan">) {
  const { facultyId, departmentId } = await params
  const { plan, activity } = await searchParams
  return (
    <PlanClient
      initialPlan={typeof plan === "string" ? plan : null}
      initialActivity={typeof activity === "string" ? activity : null}
      scope={{ departmentId, basePath: `/iqac/faculties/${facultyId}/departments/${departmentId}` }}
    />
  )
}
