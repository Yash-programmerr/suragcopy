"use client";

import Link from "next/link";
import { motion } from "framer-motion";

import { transition } from "@/design/motion";
import { cn } from "@/lib/cn";
import type { NavEntry } from "@/lib/navigation";
import { Tooltip } from "@/components/ui/tooltip";

/**
 * Rail navigation item. The active indicator is a single shared element
 * (`layoutId`) that glides between items, so selection reads as movement
 * of one thing rather than two things swapping.
 */
export function NavItem({ entry, active, expanded }: { entry: NavEntry; active: boolean; expanded: boolean }) {
  const Icon = entry.icon;
  return (
    <Tooltip content={entry.label} side="right" disabled={expanded}>
      <Link
        href={entry.href}
        aria-current={active ? "page" : undefined}
        aria-label={expanded ? undefined : entry.label}
        className={cn(
          "focus-ring group relative flex h-10 items-center gap-3 rounded-control px-[13px] text-ink3 transition-colors duration-150 hover:bg-raised/70 hover:text-ink",
          active && "text-ink"
        )}
      >
        {active && (
          <motion.span
            layoutId="rail-active"
            transition={transition.panel}
            aria-hidden
            className="absolute inset-y-1.5 -left-[7px] w-[2px] rounded-full bg-accent"
          />
        )}
        <Icon aria-hidden className={cn("size-[18px] shrink-0 transition-colors", active && "text-accent")} strokeWidth={1.75} />
        <span className={cn("truncate text-label transition-opacity duration-150", expanded ? "opacity-100" : "sr-only")}>{entry.label}</span>
      </Link>
    </Tooltip>
  );
}
