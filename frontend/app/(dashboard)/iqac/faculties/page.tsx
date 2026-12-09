import type { Metadata } from "next"
import { FacultiesClient } from "./faculties-client"

export const metadata: Metadata = { title: "Faculties" }

export default function FacultiesPage() {
  return <FacultiesClient />
}
