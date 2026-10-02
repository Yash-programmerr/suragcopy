"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";
import { NAV, isActive } from "@/lib/navigation";

/** Phone navigation: five primary destinations. Settings lives in the header menu. */
export function MobileTabBar() {
  const pathname = usePathname();
  return (
    <nav aria-label="Primary" className="safe-bottom flex shrink-0 border-t border-line bg-surface md:hidden">
      {NAV.filter((n) => n.group === "primary").map(({ href, label, icon: Icon }) => {
        const active = isActive(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "focus-ring-inset relative flex h-[60px] flex-1 flex-col items-center justify-center gap-1 text-ink3 transition-colors",
              active && "text-ink"
            )}
          >
            {active && <span aria-hidden className="absolute inset-x-5 top-0 h-[2px] rounded-full bg-accent" />}
            <Icon aria-hidden className={cn("size-5", active && "text-accent")} strokeWidth={1.75} />
            <span className="text-micro">{label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
