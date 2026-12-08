/* eslint-disable @next/next/no-img-element -- static brand SVGs, nothing to optimize */
import { cn } from "@/lib/utils"

/** The OBELytics mark (ring, rising line, amber dot), swapped for the light version in dark mode. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <>
      <img src="/brand/obelytics-mark.svg" alt="OBELytics" className={cn("dark:hidden", className)} />
      <img src="/brand/obelytics-mark-on-dark.svg" alt="OBELytics" className={cn("hidden dark:block", className)} />
    </>
  )
}

/** The full OBELytics logo: mark and wordmark. Size it by height; the width follows. */
export function BrandLogo({ className }: { className?: string }) {
  return (
    <>
      <img src="/brand/obelytics-logo.svg" alt="OBELytics" className={cn("w-auto dark:hidden", className)} />
      <img src="/brand/obelytics-logo-on-dark.svg" alt="OBELytics" className={cn("hidden w-auto dark:block", className)} />
    </>
  )
}
