import { cn } from "@/lib/cn";

/**
 * Label + value pair for metadata (sensor, cloud cover, GSD, revisit…).
 * Rule: label is quiet, value carries weight. Numbers are always tabular.
 */
export function Readout({
  label,
  value,
  unit,
  size = "md",
  mono,
  className,
}: {
  label: string;
  value: React.ReactNode;
  unit?: string;
  size?: "sm" | "md" | "lg";
  mono?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <dt className="truncate text-meta text-ink3">{label}</dt>
      <dd
        className={cn(
          "num flex flex-wrap items-baseline gap-x-1 break-words text-ink",
          size === "sm" && "text-body",
          size === "md" && "text-subhead",
          size === "lg" && "text-title",
          mono && "font-mono text-body tracking-normal"
        )}
      >
        {value}
        {unit && <span className="text-meta font-normal text-ink3">{unit}</span>}
      </dd>
    </div>
  );
}
