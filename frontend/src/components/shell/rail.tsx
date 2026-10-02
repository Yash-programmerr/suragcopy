"use client";

import { usePathname } from "next/navigation";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";

import { Logo } from "@/components/brand/logo";
import { IconButton } from "@/components/ui/icon-button";
import { cn } from "@/lib/cn";
import { NAV, isActive } from "@/lib/navigation";
import { NavItem } from "./nav-item";

/**
 * The instrument rail. 64px icon column by default. Expanding it overlays
 * the workspace instead of pushing it, so a map underneath never resizes
 * (and never re-renders tiles) when the rail toggles.
 */
export function Rail({ expanded, onToggle }: { expanded: boolean; onToggle: () => void }) {
  const pathname = usePathname();
  const primary = NAV.filter((n) => n.group === "primary");
  const secondary = NAV.filter((n) => n.group === "secondary");

  return (
    <aside
      className={cn(
        "absolute inset-y-0 left-0 flex flex-col border-r border-line bg-surface transition-[width,box-shadow] duration-200 ease-out",
        expanded ? "w-rail-open shadow-float" : "w-rail"
      )}
    >
      <div className="flex h-topbar shrink-0 items-center border-b border-line px-[18px]">
        <Logo showWordmark={expanded} />
      </div>

      <nav aria-label="Primary" className="flex flex-1 flex-col gap-1 px-[7px] py-3">
        {primary.map((entry) => (
          <NavItem key={entry.href} entry={entry} active={isActive(pathname, entry.href)} expanded={expanded} />
        ))}
      </nav>

      <div className="flex flex-col gap-1 border-t border-line px-[7px] py-3">
        {secondary.map((entry) => (
          <NavItem key={entry.href} entry={entry} active={isActive(pathname, entry.href)} expanded={expanded} />
        ))}
        <div className={cn("flex pt-1", expanded ? "justify-end pr-1" : "justify-center")}>
          <IconButton
            label={expanded ? "Collapse navigation" : "Expand navigation"}
            shortcut="["
            tooltipSide="right"
            aria-expanded={expanded}
            onClick={onToggle}
            size="sm"
          >
            {expanded ? <PanelLeftClose /> : <PanelLeftOpen />}
          </IconButton>
        </div>
      </div>
    </aside>
  );
}
