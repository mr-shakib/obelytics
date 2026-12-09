"use client"

import { useEffect } from "react"
import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { Loader2 } from "lucide-react"
import { useIqacMe } from "@/components/iqac/use-iqac"
import { iqacStructureApi, structureKeys } from "@/lib/api/iqac-structure"

/** Sends a department QA focal person to their department's page; anyone else to the faculties. */
export function MyDepartmentClient() {
  const router = useRouter()
  const { data: me, isLoading } = useIqacMe()
  const departmentId = me?.department_id ?? null
  const { data, error } = useQuery({
    queryKey: structureKeys.department(departmentId ?? ""),
    queryFn: () => iqacStructureApi.department(departmentId!),
    enabled: !!departmentId,
  })

  useEffect(() => {
    if (isLoading) return
    if (!departmentId || error) router.replace("/iqac/faculties")
    else if (data) router.replace(`/iqac/faculties/${data.faculty.id}/departments/${data.department.id}`)
  }, [isLoading, departmentId, data, error, router])

  return (
    <p className="flex items-center gap-2 text-sm text-muted-foreground">
      <Loader2 className="h-4 w-4 animate-spin" /> Opening your department…
    </p>
  )
}
