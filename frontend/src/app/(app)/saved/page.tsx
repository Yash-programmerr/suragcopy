"use client";

import * as React from "react";

import { PageContainer, PageHeader } from "@/components/shell/page";
import { ErrorState } from "@/components/ui/error-state";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/input";
import { InvestigationList } from "@/features/investigations/components/investigation-list";
import { matchesQuery, sortInvestigations } from "@/features/investigations/utils/filter-sort";
import { useInvestigations } from "@/features/investigations/hooks/use-investigations";
import { SavedEmptyState } from "@/features/saved/components/saved-empty-state";
import { useSaved } from "@/features/saved/hooks/use-saved";

const DESCRIPTION = "Investigations you've kept for quick access, whatever state they're in.";

export default function SavedPage() {
  const [query, setQuery] = React.useState("");
  const { investigations, loading, error, refresh } = useInvestigations();
  const { savedIds, toggleSaved } = useSaved();

  const saved = React.useMemo(
    () => sortInvestigations(investigations.filter((inv) => savedIds.has(inv.id)), "updated"),
    [investigations, savedIds]
  );
  const filtered = React.useMemo(() => saved.filter((inv) => matchesQuery(inv, query)), [saved, query]);

  const showEmptyState = !loading && saved.length === 0;

  return (
    <PageContainer>
      <PageHeader title="Saved" description={DESCRIPTION} />

      {error && <ErrorState title="Saved investigations unavailable" description="Could not load your investigations." detail={error} action={<Button onClick={() => void refresh()}>Retry</Button>} />}

      {showEmptyState ? (
        <SavedEmptyState />
      ) : (
        <>
          {/* Keep this minimal — a search box is enough; the full filter/sort
              set from /investigations would be overkill for a short, curated list. */}
          {(loading || saved.length > 3) && (
            <SearchInput
              label="Search saved investigations"
              placeholder="Search saved investigations"
              value={query}
              onValueChange={setQuery}
              className="mb-5 sm:max-w-sm"
            />
          )}

          <p aria-live="polite" className="mb-4 text-meta text-ink3">
            {loading
              ? "Loading saved investigations…"
              : `${filtered.length} saved ${filtered.length === 1 ? "investigation" : "investigations"}`}
          </p>

          <InvestigationList
            investigations={filtered}
            loading={loading}
            savedIds={savedIds}
            onToggleSave={toggleSaved}
            origin="saved"
            hasActiveFilters={query.trim().length > 0}
            onClearFilters={() => setQuery("")}
            noMatchDescription={query.trim() ? `No saved investigations match “${query.trim()}”.` : undefined}
          />
        </>
      )}
    </PageContainer>
  );
}
