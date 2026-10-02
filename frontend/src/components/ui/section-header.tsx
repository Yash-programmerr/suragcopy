import { cn } from "@/lib/cn";

/** Title + optional description and actions. `level` sets semantics AND scale. */
export function SectionHeader({
  title,
  description,
  actions,
  level = 2,
  className,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  level?: 1 | 2 | 3;
  className?: string;
}) {
  const Tag = (`h${level}`) as "h1" | "h2" | "h3";
  const scale = level === 1 ? "text-title" : level === 2 ? "text-heading" : "text-subhead";
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-x-6 gap-y-3", className)}>
      <div className="min-w-0 max-w-prose">
        <Tag className={cn(scale, "text-ink")}>{title}</Tag>
        {description && <p className="mt-1.5 text-body text-ink2">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}
