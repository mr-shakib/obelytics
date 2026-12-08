"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { Bot, ChevronLeft, ChevronRight, ChevronDown, Settings } from "lucide-react"
import { useQueryClient } from "@tanstack/react-query"
import type { QueryClient } from "@tanstack/react-query"
import { cn } from "@/lib/utils"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { useAppStore } from "@/lib/stores/app-store"
import { useAuthStore } from "@/lib/stores/auth-store"
import { usePermissions } from "@/hooks/use-permission"
import { prefetchRoute } from "@/lib/prefetch"
import { useI18n } from "@/lib/i18n"
import {
  NAV_GROUPS,
  NAV_GROUP_META,
  isNavItemActive,
  getHomeHref,
  getActiveNavGroup,
  getVisibleNavItems,
  type NavGroup,
  type NavItem,
} from "@/lib/navigation"
import { BrandLogo, BrandMark } from "@/components/shared/brand"

function NavItemLink({
  item,
  active,
  qc,
  onNavigate,
  className,
}: {
  item: NavItem
  active: boolean
  qc: QueryClient
  onNavigate?: () => void
  className?: string
}) {
  const { t } = useI18n()
  return (
    <Link
      href={item.href}
      onMouseEnter={() => prefetchRoute(qc, item.href)}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-lg px-2.5 text-[13.5px]",
        "transition-colors duration-150 [&>svg]:size-[17px] [&>svg]:shrink-0",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-offset-1 focus-visible:ring-offset-sidebar",
        active
          ? "bg-sidebar-primary/10 font-semibold text-sidebar-primary"
          : "font-medium text-sidebar-foreground/85 hover:bg-sidebar-accent hover:text-sidebar-foreground",
        className
      )}
    >
      {active && (
        <span
          aria-hidden
          className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-sidebar-primary"
        />
      )}
      <item.icon
        aria-hidden
        strokeWidth={active ? 2.25 : 2}
        className={cn(
          "transition-colors",
          active
            ? "text-sidebar-primary"
            : "text-sidebar-foreground/70 group-hover:text-sidebar-primary"
        )}
      />
      <span className="truncate">{t.nav.items[item.href] ?? item.label}</span>
    </Link>
  )
}

function GroupSection({
  group,
  items,
  collapsed,
  expanded,
  onToggle,
  pathname,
  qc,
}: {
  group: NavGroup
  items: NavItem[]
  collapsed: boolean
  expanded: boolean
  onToggle: () => void
  pathname: string
  qc: QueryClient
}) {
  const [flyoutOpen, setFlyoutOpen] = useState(false)
  const { t } = useI18n()
  const meta = NAV_GROUP_META[group]
  const groupLabel = t.nav.groups[group] ?? meta.label
  const Icon = meta.icon
  const containsActive = items.some((item) => isNavItemActive(item, pathname))

  // The flyout is for quick hover navigation — suppress it when the group's
  // items are already visible inline right below the header.
  const showFlyout = flyoutOpen && (collapsed || !expanded)

  return (
    <div>
      <Popover
        open={showFlyout}
        onOpenChange={(open, eventDetails) => {
          if (!open) {
            setFlyoutOpen(false)
            return
          }
          // Open on hover always; on click only in collapsed mode (in expanded
          // mode a click means "toggle the inline accordion", handled below).
          if (eventDetails.reason === "trigger-hover" || collapsed) {
            setFlyoutOpen(true)
          }
        }}
      >
        <PopoverTrigger
          openOnHover
          delay={150}
          closeDelay={120}
          onClick={() => {
            if (!collapsed) {
              setFlyoutOpen(false)
              onToggle()
            }
          }}
          aria-label={collapsed ? groupLabel : undefined}
          aria-expanded={collapsed ? undefined : expanded}
          className={cn(
            "group relative flex h-10 items-center rounded-lg text-[14px]",
            "transition-colors duration-150",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-offset-1 focus-visible:ring-offset-sidebar",
            collapsed ? "w-11 justify-center" : "w-full gap-3 px-2.5",
            containsActive
              ? "font-semibold text-sidebar-foreground"
              : "font-medium text-sidebar-foreground/85",
            collapsed && containsActive && "bg-sidebar-primary/10",
            "hover:bg-sidebar-accent hover:text-sidebar-foreground",
            collapsed && "mx-auto"
          )}
        >
          {containsActive && !expanded && !collapsed && (
            <span aria-hidden className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-sidebar-primary" />
          )}
          <Icon
            aria-hidden
            className={cn(
              "size-[18px] shrink-0 transition-colors",
              containsActive
                ? "text-sidebar-primary"
                : "text-sidebar-foreground/70 group-hover:text-sidebar-primary"
            )}
          />
          {!collapsed && (
            <>
              <span className="flex-1 truncate text-left">{groupLabel}</span>
              <ChevronDown
                className={cn(
                  "size-4 shrink-0 text-sidebar-foreground/55 transition-transform duration-200",
                  expanded && "rotate-180"
                )}
              />
            </>
          )}
        </PopoverTrigger>

        <PopoverContent
          side="right"
          align="start"
          sideOffset={10}
          className="w-56 gap-0 p-1.5"
        >
          <p className="mb-1 px-2 pt-1 text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
            {groupLabel}
          </p>
          <div className="space-y-0.5">
            {items.map((item) => (
              <NavItemLink
                key={item.href}
                item={item}
                active={isNavItemActive(item, pathname)}
                qc={qc}
                onNavigate={() => setFlyoutOpen(false)}
              />
            ))}
          </div>
        </PopoverContent>
      </Popover>

      {/* Inline accordion items */}
      {!collapsed && expanded && (
        <div className="animate-in fade-in slide-in-from-top-1 mt-0.5 space-y-0.5 duration-150">
          <div className="ml-[20px] space-y-0.5 border-l border-sidebar-border pl-2">
            {items.map((item) => (
              <NavItemLink
                key={item.href}
                item={item}
                active={isNavItemActive(item, pathname)}
                qc={qc}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function Sidebar() {
  const pathname = usePathname()
  const router = useRouter()
  const qc = useQueryClient()
  const collapsed = useAppStore((s) => s.sidebarCollapsed)
  const toggleSidebar = useAppStore((s) => s.toggleSidebar)
  const { user } = useAuthStore()
  const permissions = usePermissions()

  const visibleItems = getVisibleNavItems(permissions)
  const visibleHrefs = visibleItems.map((item) => item.href).join("|")
  const homeHref = getHomeHref(permissions)
  const activeGroup = getActiveNavGroup(pathname, visibleItems)

  // Single-open accordion; the group containing the current page opens
  // automatically on navigation, and clicking a header toggles it manually.
  const [expandedGroup, setExpandedGroup] = useState<NavGroup | null>(activeGroup)
  const [prevActiveGroup, setPrevActiveGroup] = useState(activeGroup)
  if (prevActiveGroup !== activeGroup) {
    setPrevActiveGroup(activeGroup)
    setExpandedGroup(activeGroup)
  }

  const groups = NAV_GROUPS
    .map((group) => ({
      group,
      items: visibleItems.filter((item) => item.group === group),
    }))
    .filter(({ items }) => items.length > 0)

  const displayName =
    (user?.full_name ?? `${user?.first_name ?? ""} ${user?.last_name ?? ""}`.trim()) || "User"
  const initials =
    displayName
      .split(" ")
      .map((w: string) => w[0] ?? "")
      .slice(0, 2)
      .join("")
      .toUpperCase() || "U"
  const roleLabel = user?.email ?? "Account settings"

  useEffect(() => {
    for (const href of visibleHrefs.split("|")) {
      if (href) router.prefetch(href)
    }
  }, [router, visibleHrefs])

  return (
    <aside
      className={cn(
        "relative m-3 flex h-[calc(100dvh-1.5rem)] shrink-0 flex-col overflow-hidden",
        "rounded-[22px] border border-sidebar-border bg-sidebar shadow-sm",
        "transition-[width] duration-200 ease-out",
        collapsed ? "w-[72px]" : "w-[252px]"
      )}
    >
      {/* ── Brand header ── */}
      <div
        className={cn(
          "flex h-[62px] shrink-0 items-center border-b border-sidebar-border/40",
          collapsed ? "justify-center px-2" : "gap-3 px-4"
        )}
      >
        <Link href={homeHref} className="flex shrink-0 items-center" aria-label="OBELytics home">
          {collapsed ? <BrandMark className="size-9" /> : <BrandLogo className="h-8" />}
        </Link>
      </div>

      {/* ── Grouped navigation ── */}
      <ScrollArea className="min-h-0 flex-1">
        <nav aria-label="Main" className={cn("space-y-1 py-3", collapsed ? "px-2" : "px-2.5")}>
          {groups.map(({ group, items }) => (
            group === "Copilot" ? (
              collapsed ? (
                <Tooltip key={group}>
                  <TooltipTrigger render={<span className="flex justify-center" />}>
                    <Link
                      href={items[0].href}
                      aria-current={isNavItemActive(items[0], pathname) ? "page" : undefined}
                      aria-label="OBE Copilot"
                      className={cn(
                        "flex size-11 items-center justify-center rounded-lg transition-colors",
                        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-offset-1 focus-visible:ring-offset-sidebar",
                        isNavItemActive(items[0], pathname)
                          ? "bg-sidebar-primary/10 text-sidebar-primary"
                          : "text-sidebar-foreground/70 hover:bg-sidebar-accent hover:text-sidebar-primary"
                      )}
                    >
                      <Bot aria-hidden className="size-[18px]" />
                    </Link>
                  </TooltipTrigger>
                  <TooltipContent side="right" sideOffset={8}>OBE Copilot</TooltipContent>
                </Tooltip>
              ) : (
                <NavItemLink
                  key={group}
                  item={items[0]}
                  active={isNavItemActive(items[0], pathname)}
                  qc={qc}
                  className="h-10 text-[14px] [&>svg]:size-[18px]"
                />
              )
            ) : (
              <GroupSection
                key={group}
                group={group}
                items={items}
                collapsed={collapsed}
                expanded={expandedGroup === group}
                onToggle={() =>
                  setExpandedGroup((current) => (current === group ? null : group))
                }
                pathname={pathname}
                qc={qc}
              />
            )
          ))}
        </nav>
      </ScrollArea>

      {/* ── Collapse / expand toggle ── */}
      <div
        className={cn(
          "shrink-0 border-t border-sidebar-border/30 px-2 py-1.5",
          collapsed ? "flex justify-center" : "flex justify-end"
        )}
      >
        <button
          type="button"
          onClick={toggleSidebar}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="flex size-8 items-center justify-center rounded-xl text-sidebar-foreground/65 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
        >
          {collapsed
            ? <ChevronRight aria-hidden className="size-4" />
            : <ChevronLeft aria-hidden className="size-4" />}
        </button>
      </div>

      {/* ── User footer ── */}
      <div className="shrink-0 border-t border-sidebar-border/40 p-2">
        {collapsed ? (
          <Tooltip>
            <TooltipTrigger render={<span className="flex justify-center" />}>
              <Link
                href="/profile"
                aria-label={`${displayName}: account settings`}
                className="flex size-10 items-center justify-center rounded-xl transition-colors hover:bg-sidebar-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
              >
                <Avatar size="sm" className="size-8 rounded-xl">
                  <AvatarFallback className="rounded-xl bg-sidebar-primary text-[11px] font-bold text-sidebar-primary-foreground">
                    {initials}
                  </AvatarFallback>
                </Avatar>
              </Link>
            </TooltipTrigger>
            <TooltipContent side="right" sideOffset={8}>
              {displayName}
            </TooltipContent>
          </Tooltip>
        ) : (
          <Link
            href="/profile"
            className="flex w-full items-center gap-2.5 rounded-xl p-2 transition-colors hover:bg-sidebar-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
          >
            <Avatar size="sm" className="size-8 shrink-0 rounded-xl">
              <AvatarFallback className="rounded-xl bg-sidebar-primary text-[11px] font-bold text-sidebar-primary-foreground">
                {initials}
              </AvatarFallback>
            </Avatar>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[13px] font-semibold leading-tight text-sidebar-foreground">
                {displayName}
              </p>
              <p className="mt-0.5 truncate text-[11px] leading-tight text-sidebar-foreground/65">
                {roleLabel}
              </p>
            </div>
            <Settings aria-hidden className="size-4 shrink-0 text-sidebar-foreground/55" />
          </Link>
        )}
      </div>
    </aside>
  )
}
