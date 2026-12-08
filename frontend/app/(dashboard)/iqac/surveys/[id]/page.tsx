import type { Metadata } from "next"
import { SurveyDetailClient } from "./survey-detail-client"

export const metadata: Metadata = { title: "Survey" }

interface Props {
  params: Promise<{ id: string }>
}

export default async function SurveyPage({ params }: Props) {
  const { id } = await params
  return <SurveyDetailClient id={id} />
}
