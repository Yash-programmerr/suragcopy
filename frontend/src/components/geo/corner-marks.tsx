import { cn } from "@/lib/cn";

/**
 * Registration marks for an area of interest or evidence frame.
 * Wrap content (or use as an empty absolutely-positioned frame).
 * These are the visual signature of "this region is being examined".
 */
export function CornerMarks({
  className,
  tone = "accent",
  size = 12,
  children,
}: {
  className?: string;
  tone?: "accent" | "ink" | "warn";
  size?: number;
  children?: React.ReactNode;
}) {
  const color = tone === "accent" ? "border-accent" : tone === "warn" ? "border-warn" : "border-ink2";
  const corner = (pos: string) => (
    <span
      aria-hidden
      style={{ width: size, height: size }}
      className={cn("pointer-events-none absolute border-0", color, pos)}
    />
  );
  return (
    <div className={cn("relative", className)}>
      {corner("left-0 top-0 border-l-[1.5px] border-t-[1.5px]")}
      {corner("right-0 top-0 border-r-[1.5px] border-t-[1.5px]")}
      {corner("bottom-0 left-0 border-b-[1.5px] border-l-[1.5px]")}
      {corner("bottom-0 right-0 border-b-[1.5px] border-r-[1.5px]")}
      {children}
    </div>
  );
}
