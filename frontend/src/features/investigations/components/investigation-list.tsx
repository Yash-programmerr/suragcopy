import Link from "next/link";
import { FolderSearch, SearchX } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import type { Investigation } from "@/features/overview/types";
import type { AnalyzeOrigin } from "@/lib/analyze-route";

import { InvestigationCard } from "./investigation-card";
import { InvestigationCardSkeleton } from "./investigation-card-skeleton";

const SKELETON_ROWS = [0, 1, 2, 3];

/**
 * Renders the investigation list itself, or whichever state applies:
 * loading, no investigations at all, or none matching the current
 * search/filters. Shared by /investigations and /saved so both stay
 * visually and behaviourally consistent.
 */
export function InvestigationList({
  investigations,
  loading,
  savedIds,
  onToggleSave,
  origin,
  hasActiveFilters,
  onClearFilters,
  noMatchDescription,
  emptyTitle = "No investigations yet",
  emptyDescription = "Start an analysis and it will be tracked here as an investigation.",
  emptyHref = "/analyze",
  emptyCta = "Start an analysis",
}: {
  investigations: Investigation[];
  loading?: boolean;
  savedIds: Set<string>;
  onToggleSave: (id: string) => void;
  /** Which page this list is rendered on, passed down so each card's Analyze link carries it. */
  origin: AnalyzeOrigin;
  hasActiveFilters?: boolean;
  onClearFilters?: () => void;
  /** Overrides the generic "no matches" copy with something specific to the active filter. */
  noMatchDescription?: string;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyHref?: string;
  emptyCta?: string;
}) {
  if (loading) {
    return (
      <ul aria-hidden className="flex flex-col gap-3">
        {SKELETON_ROWS.map((i) => (
          <li key={i}>
            <InvestigationCardSkeleton />
          </li>
        ))}
      </ul>
    );
  }

  if (investigations.length === 0) {
    if (hasActiveFilters) {
      return (
        <Card>
          <EmptyState
            visual={<SearchX className="size-8" strokeWidth={1.25} />}
            title="No matching investigations"
            description={noMatchDescription ?? "Try a different search term, or clear the filters to see everything."}
            action={
              onClearFilters && (
                <Button variant="secondary" onClick={onClearFilters}>
                  Clear filters
                </Button>
              )
            }
          />
        </Card>
      );
    }
    return (
      <Card>
        <EmptyState
          visual={<FolderSearch className="size-8" strokeWidth={1.25} />}
          title={emptyTitle}
          description={emptyDescription}
          action={
            <Button asChild variant="secondary">
              <Link href={emptyHref}>{emptyCta}</Link>
            </Button>
          }
        />
      </Card>
    );
  }

  return (
    <ul aria-label="Investigations" className="flex flex-col gap-3">
      {investigations.map((investigation) => (
        <li key={investigation.id}>
          <InvestigationCard
            investigation={investigation}
            saved={savedIds.has(investigation.id)}
            onToggleSave={onToggleSave}
            origin={origin}
          />
        </li>
      ))}
    </ul>
  );
}
