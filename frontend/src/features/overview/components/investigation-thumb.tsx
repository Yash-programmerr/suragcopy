import { Crosshair } from "lucide-react";
import { CornerMarks } from "@/components/geo/corner-marks";
import { cn } from "@/lib/cn";

export function InvestigationThumb({
  size = "sm",
  className,
}: {
  /** "sm" (default, list rows) or "md" (denser cards that want more presence). */
  size?: "sm" | "md";
  className?: string;
}) {
  const dims = size === "md" ? "size-14" : "size-10";
  return (
    <CornerMarks tone="ink" size={size === "md" ? 9 : 7} className={cn(dims, "flex shrink-0 items-center justify-center overflow-hidden rounded-[3px] bg-well text-ink3", className)}>
      <Crosshair aria-hidden size={size === "md" ? 20 : 16} strokeWidth={1.5} />
    </CornerMarks>
  );
}
