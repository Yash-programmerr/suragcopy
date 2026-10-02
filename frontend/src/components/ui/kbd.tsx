import { cn } from "@/lib/cn";

/** Keyboard shortcut keycap. */
export function Kbd({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <kbd
      className={cn(
        "inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-chip border border-line-strong bg-well px-1 font-sans text-micro text-ink2",
        className
      )}
    >
      {children}
    </kbd>
  );
}
