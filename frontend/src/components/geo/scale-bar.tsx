import { cn } from "@/lib/cn";

/** Alternating-segment scale bar driven by the current map viewport. */
export function ScaleBar({ label = "10 km", width = 96, className }: { label?: string; width?: number; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-1", className)} aria-label={`Scale ${label}`}>
      <div className="flex h-1 overflow-hidden rounded-[1px] border border-ink2/70" style={{ width }}>
        <span className="flex-1 bg-ink2/70" />
        <span className="flex-1" />
        <span className="flex-1 bg-ink2/70" />
        <span className="flex-1" />
      </div>
      <span className="text-micro text-ink2">{label}</span>
    </div>
  );
}
