import Link from "next/link";
import { ChevronRight } from "lucide-react";

import { cn } from "@/lib/cn";

export interface Crumb {
  label: string;
  href?: string;
}

/** Last crumb is the current page and is not a link. */
export function Breadcrumb({ items, className }: { items: Crumb[]; className?: string }) {
  return (
    <nav aria-label="Breadcrumb" className={cn("min-w-0", className)}>
      <ol className="flex min-w-0 items-center gap-1.5 text-body">
        {items.map((item, i) => {
          const last = i === items.length - 1;
          return (
            <li key={item.label} className="flex min-w-0 items-center gap-1.5">
              {i > 0 && <ChevronRight aria-hidden className="size-3.5 shrink-0 text-ink4" />}
              {last || !item.href ? (
                <span aria-current={last ? "page" : undefined} className={cn("truncate", last ? "text-label text-ink" : "text-ink3")}>
                  {item.label}
                </span>
              ) : (
                <Link href={item.href} className="focus-ring truncate rounded-chip text-ink3 transition-colors hover:text-ink">
                  {item.label}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
