import { Loader2 } from "lucide-react";

import { cn } from "@/lib/cn";

/** Indeterminate spinner. Motion-safe; falls back to a static glyph. */
export function Spinner({ className }: { className?: string }) {
  return <Loader2 aria-hidden className={cn("size-4 animate-spin text-current motion-reduce:animate-none", className)} />;
}

/** Inline loading message with polite live-region semantics. */
export function LoadingState({ label = "Loading", className }: { label?: string; className?: string }) {
  return (
    <div role="status" aria-live="polite" className={cn("flex items-center gap-2.5 text-body text-ink2", className)}>
      <Spinner className="text-accent" />
      <span>{label}</span>
    </div>
  );
}
