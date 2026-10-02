import * as React from "react";

import { cn } from "@/lib/cn";

/**
 * Panel: a structured container with header / body / footer regions.
 * `floating` renders the translucent map-overlay treatment and should be
 * used only for panels that sit above a map or imagery canvas.
 */
export function Panel({
  floating,
  className,
  ...props
}: React.HTMLAttributes<HTMLElement> & { floating?: boolean }) {
  return (
    <section
      className={cn("flex min-h-0 flex-col overflow-hidden rounded-panel", floating ? "surface-float" : "border border-line bg-surface", className)}
      {...props}
    />
  );
}

export function PanelHeader({
  title,
  meta,
  actions,
  className,
}: {
  title: string;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("flex h-11 shrink-0 items-center justify-between gap-3 border-b border-line px-4", className)}>
      <div className="flex min-w-0 items-baseline gap-2.5">
        <h2 className="truncate text-label text-ink">{title}</h2>
        {meta && <span className="truncate text-meta text-ink3">{meta}</span>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-1">{actions}</div>}
    </header>
  );
}

export function PanelBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("min-h-0 flex-1 overflow-y-auto p-4", className)} {...props} />;
}

export function PanelFooter({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <footer className={cn("flex shrink-0 items-center justify-between gap-3 border-t border-line px-4 py-3", className)} {...props} />;
}
