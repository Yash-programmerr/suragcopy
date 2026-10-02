import { cn } from "@/lib/cn";

export function Divider({
  orientation = "horizontal",
  label,
  className,
}: {
  orientation?: "horizontal" | "vertical";
  label?: string;
  className?: string;
}) {
  if (orientation === "vertical") {
    return <div role="separator" aria-orientation="vertical" className={cn("h-full w-px self-stretch bg-line", className)} />;
  }
  if (label) {
    return (
      <div role="separator" className={cn("flex items-center gap-3 text-micro text-ink3", className)}>
        <span className="h-px flex-1 bg-line" />
        {label}
        <span className="h-px flex-1 bg-line" />
      </div>
    );
  }
  return <div role="separator" className={cn("h-px w-full bg-line", className)} />;
}
