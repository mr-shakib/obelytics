import type { Metadata } from "next"
import { MyDepartmentClient } from "./my-department-client"

export const metadata: Metadata = { title: "My Department" }

export default function MyDepartmentPage() {
  return <MyDepartmentClient />
}
