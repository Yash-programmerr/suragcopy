import { AlertTriangle } from "lucide-react";

import { cn } from "@/lib/cn";

/**
 * Says what went wrong and what to do next. No apologies, no vague copy.
 * `detail` is the technical cause, rendered in mono for copy/paste.
 */
export function ErrorState({
  title,
  description,
  detail,
  action,
  className,
}: {
  title: string;
  description?: string;
  detail?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div role="alert" className={cn("flex flex-col items-start gap-3 rounded-panel border border-danger/30 bg-danger/[0.06] p-4", className)}>
      <div className="flex items-start gap-3">
        <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />
        <div>
          <p className="text-label text-ink">{title}</p>
          {description && <p className="mt-1 text-body text-ink2">{description}</p>}
        </div>
      </div>
      {detail && <code className="w-full break-all rounded-control bg-well px-2.5 py-1.5 font-mono text-micro text-ink2">{detail}</code>}
      {action}
    </div>
  );
}
