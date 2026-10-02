import Link from "next/link";

import { PageContainer, PageHeader } from "@/components/shell/page";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Phase 2A placeholder surface. The ghost rows sketch the density and
 * rhythm of the real screen (rows, tiles) without inventing data.
 */
export function PlaceholderPage({
  title,
  description,
  emptyTitle,
  emptyDescription,
  cta,
  ghost,
  visual,
}: {
  title: string;
  description: string;
  emptyTitle: string;
  emptyDescription: string;
  cta: { label: string; href: string };
  ghost: "rows" | "tiles";
  visual: React.ReactNode;
}) {
  return (
    <PageContainer>
      <PageHeader title={title} description={description} />
      <Card className="relative overflow-hidden">
        <div aria-hidden className="pointer-events-none select-none opacity-[0.35] [mask-image:linear-gradient(to_bottom,#000,transparent_92%)]">
          {ghost === "rows" ? (
            <div className="divide-y divide-line">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="flex items-center gap-4 px-5 py-4">
                  <Skeleton still className="size-12 shrink-0" />
                  <div className="flex-1 space-y-2">
                    <Skeleton still className="h-3 w-1/3" />
                    <Skeleton still className="h-2.5 w-2/3" />
                  </div>
                  <Skeleton still className="hidden h-2 w-24 sm:block" />
                </div>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 p-5 md:grid-cols-3">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} still className="aspect-[4/3]" />
              ))}
            </div>
          )}
        </div>
        <EmptyState
          className="absolute inset-0"
          visual={visual}
          title={emptyTitle}
          description={emptyDescription}
          action={
            <Button asChild variant="secondary">
              <Link href={cta.href}>{cta.label}</Link>
            </Button>
          }
        />
      </Card>
    </PageContainer>
  );
}
