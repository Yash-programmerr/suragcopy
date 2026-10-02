import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

/** Mirrors InvestigationCard's geometry so the loading → loaded swap doesn't jump. */
export function InvestigationCardSkeleton() {
  return (
    <Card className="flex items-start gap-4 p-4">
      <Skeleton className="size-14 shrink-0 rounded-[3px]" />
      <div className="min-w-0 flex-1 space-y-2.5">
        <Skeleton className="h-3 w-1/3" />
        <Skeleton className="h-2.5 w-2/3" />
        <Skeleton className="h-2.5 w-2/5" />
      </div>
    </Card>
  );
}
