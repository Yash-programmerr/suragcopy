import { cn } from "@/lib/cn";

/** Placeholder block. A single soft sweep; static under reduced motion. */
export function Skeleton({ className, still }: { className?: string; still?: boolean }) {
  return (
    <div aria-hidden className={cn("relative overflow-hidden rounded-control bg-raised", className)}>
      {!still && <div className="absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent via-ink/[0.05] to-transparent animate-shimmer motion-reduce:hidden" />}
    </div>
  );
}
