import type { Metadata } from "next"
import { PublicSurveyClient } from "./public-survey-client"

export const metadata: Metadata = { title: "Survey", robots: { index: false, follow: false } }

interface Props {
  params: Promise<{ token: string }>
}

export default async function PublicSurveyPage({ params }: Props) {
  const { token } = await params
  return <PublicSurveyClient token={token} />
}
