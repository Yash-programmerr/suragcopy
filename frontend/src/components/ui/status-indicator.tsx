import { cn } from "@/lib/cn";

export type Status = "live" | "ok" | "pending" | "warn" | "danger" | "idle";

const tone: Record<Status, string> = {
  live: "bg-ok",
  ok: "bg-ok",
  pending: "bg-warn",
  warn: "bg-warn",
  danger: "bg-danger",
  idle: "bg-ink4",
};

/**
 * Dot + label. The label is always rendered (color is never the only signal).
 * Only `live` and `pending` pulse, because they mean "something is happening".
 */
export function StatusIndicator({
  status,
  label,
  className,
  hideLabelOnSmall,
}: {
  status: Status;
  label: string;
  className?: string;
  hideLabelOnSmall?: boolean;
}) {
  const pulses = status === "live" || status === "pending";
  return (
    <span role="status" className={cn("inline-flex items-center gap-2 text-meta text-ink2", className)}>
      <span aria-hidden className="relative flex size-2">
        {pulses && <span className={cn("absolute inset-0 rounded-full opacity-60 animate-ping motion-reduce:hidden", tone[status])} />}
        <span className={cn("relative size-2 rounded-full", tone[status])} />
      </span>
      <span className={cn(hideLabelOnSmall && "sr-only sm:not-sr-only")}>{label}</span>
    </span>
  );
}
