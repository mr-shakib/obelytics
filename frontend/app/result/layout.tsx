import Link from "next/link"
import { BrandLogo } from "@/components/shared/brand"
import { LanguageToggle } from "@/components/shared/language-toggle"
import { HomeLink } from "./home-link"

/** The public result pages: no login, the same student pages behind a plain header. */
export default function PublicResultLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col bg-background">
      <header className="border-b bg-background sticky top-0 z-40 print:hidden">
        <div className="max-w-5xl mx-auto px-4 h-14 flex items-center gap-3">
          <Link href="/" aria-label="OBELytics home"><BrandLogo className="h-7" /></Link>
          <div className="flex-1" />
          <LanguageToggle />
          <HomeLink />
        </div>
      </header>
      <main className="flex-1 max-w-5xl mx-auto w-full px-4 py-6">{children}</main>
    </div>
  )
}
