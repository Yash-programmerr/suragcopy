"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Command, Info, MoreHorizontal, Palette, Settings } from "lucide-react";

import { LogoMark } from "@/components/brand/logo";
import { Breadcrumb, type Crumb } from "@/components/ui/breadcrumb";
import { IconButton } from "@/components/ui/icon-button";
import { Kbd } from "@/components/ui/kbd";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Tooltip } from "@/components/ui/tooltip";
import { investigationApi } from "@/lib/api/domain";
import { useBackendHealth } from "@/lib/hooks/use-backend-health";
import { useUtcClock } from "@/lib/hooks/use-utc-clock";
import { ANALYZE_ORIGINS, isAnalyzeOrigin } from "@/lib/analyze-route";
import { labelFor } from "@/lib/navigation";
import { useRouter } from "next/navigation";

/**
 * Breadcrumbs derived from the URL. Deeper routes append their own segments.
 * /analyze is a special case: opened from an investigation (`?inv=`), the
 * trail shows where that investigation lives and its name — e.g.
 * "Investigations › Mumbai coastal road › Analyze" — instead of the
 * generic single "Analyze" crumb, so the origin is one click away.
 */
function crumbsFor(pathname: string, params: URLSearchParams, investigationName: string | null): Crumb[] {
  if (pathname === "/analyze") {
    if (params.get("inv") && investigationName) {
      const fromParam = params.get("from");
      const origin = ANALYZE_ORIGINS[isAnalyzeOrigin(fromParam) ? fromParam : "investigations"];
      return [{ label: origin.label, href: origin.href }, { label: investigationName }, { label: "Analyze" }];
    }
    return [{ label: "Analyze" }];
  }

  const [first, ...rest] = pathname.split("/").filter(Boolean);
  if (!first) return [{ label: "Overview" }];
  const trail: Crumb[] = [{ label: labelFor("/" + first), href: rest.length ? "/" + first : undefined }];
  rest.forEach((seg, i) => trail.push({ label: decodeURIComponent(seg), href: i < rest.length - 1 ? "/" + [first, ...rest.slice(0, i + 1)].join("/") : undefined }));
  return trail;
}

export function TopBar({ onOpenPalette }: { onOpenPalette: () => void }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const router = useRouter();
  const clock = useUtcClock();
  const { state } = useBackendHealth();
  const investigationId = pathname === "/analyze" ? searchParams.get("inv") : null;
  const [breadcrumbInvestigation, setBreadcrumbInvestigation] = React.useState<{ id: string; name: string } | null>(null);

  React.useEffect(() => {
    if (!investigationId) { setBreadcrumbInvestigation(null); return; }
    let active = true;
    investigationApi.get(investigationId)
      .then((record) => { if (active) setBreadcrumbInvestigation({ id: record.id, name: record.name }); })
      .catch(() => { if (active) setBreadcrumbInvestigation(null); });
    return () => { active = false; };
  }, [investigationId]);

  const status =
    state.status === "loading"
      ? ({ s: "pending", l: "Connecting" } as const)
      : state.status === "success"
        ? ({ s: "live", l: "Backend online" } as const)
        : ({ s: "danger", l: "Backend offline" } as const);

  return (
    <header className="flex h-topbar shrink-0 items-center gap-3 border-b border-line bg-surface/80 px-3 backdrop-blur-sm md:px-5">
      <Link href="/" aria-label="SURAG overview" className="focus-ring rounded-control md:hidden">
        <LogoMark />
      </Link>

      <Breadcrumb items={crumbsFor(pathname, searchParams, breadcrumbInvestigation?.id === investigationId ? breadcrumbInvestigation.name : null)} className="flex-1" />

      <button
        type="button"
        onClick={onOpenPalette}
        aria-label="Open command palette"
        className="focus-ring hidden h-8 w-64 items-center gap-2.5 rounded-control border border-line-strong bg-well px-2.5 text-meta text-ink3 transition-colors hover:border-ink4 hover:text-ink2 sm:flex lg:w-80"
      >
        <Command aria-hidden className="size-3.5" />
        <span className="flex-1 text-left">Jump to…</span>
        <Kbd>⌘K</Kbd>
      </button>
      <IconButton label="Open command palette" shortcut="⌘K" onClick={onOpenPalette} className="sm:hidden">
        <Command />
      </IconButton>

      <div className="hidden items-center gap-4 pl-2 lg:flex">
        <Tooltip content="Coordinated Universal Time — the reference for all acquisition times">
          <span className="coord w-[10ch] text-right" suppressHydrationWarning>
            {clock ? `${clock} Z` : "––:––:–– Z"}
          </span>
        </Tooltip>
        <span aria-hidden className="h-4 w-px bg-line" />
      </div>

      <StatusIndicator status={status.s} label={status.l} hideLabelOnSmall />

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <IconButton label="Workspace menu">
            <MoreHorizontal />
          </IconButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuLabel>Workspace</DropdownMenuLabel>
          <DropdownMenuItem icon={<Settings />} onSelect={() => router.push("/settings")}>Settings</DropdownMenuItem>
          <DropdownMenuItem icon={<Palette />} onSelect={() => router.push("/system")}>Design system</DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem icon={<Info />} disabled>SURAG · Phase 2A</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
