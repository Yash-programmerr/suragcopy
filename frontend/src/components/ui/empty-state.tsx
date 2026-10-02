import { cn } from "@/lib/cn";

/**
 * An empty surface is an invitation to act: say what belongs here and
 * offer the one action that fills it. `visual` slots a small illustration.
 */
export function EmptyState({
  visual,
  title,
  description,
  action,
  className,
}: {
  visual?: React.ReactNode;
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-4 px-6 py-10 text-center", className)}>
      {visual && <div aria-hidden className="text-ink3">{visual}</div>}
      <div className="max-w-sm">
        <p className="text-subhead text-ink">{title}</p>
        {description && <p className="mt-1.5 text-body text-ink2">{description}</p>}
      </div>
      {action}
    </div>
  );
}
