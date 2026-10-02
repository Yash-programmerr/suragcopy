"use client";

import * as React from "react";

import { PageContainer, PageHeader } from "@/components/shell/page";
import { ErrorState } from "@/components/ui/error-state";
import { Button } from "@/components/ui/button";
import { InvestigationList } from "@/features/investigations/components/investigation-list";
import { useInvestigations } from "@/features/investigations/hooks/use-investigations";
import { InvestigationsToolbar } from "@/features/investigations/components/investigations-toolbar";
import { STATUS_FILTER_OPTIONS, type StatusFilter } from "@/features/investigations/data/status-options";
import { matchesQuery, matchesStatus, sortInvestigations, type SortKey } from "@/features/investigations/utils/filter-sort";
import { useSaved } from "@/features/saved/hooks/use-saved";

export default function InvestigationsPage() {
  const [query, setQuery] = React.useState("");
  const [status, setStatus] = React.useState<StatusFilter>("all");
  const [sort, setSort] = React.useState<SortKey>("updated");
  const { investigations, loading, error, refresh } = useInvestigations();
  const { savedIds, toggleSaved } = useSaved();

  const filtered = React.useMemo(() => {
    const matches = investigations.filter((inv) => matchesQuery(inv, query) && matchesStatus(inv, status));
    return sortInvestigations(matches, sort);
  }, [investigations, query, status, sort]);

  const hasActiveFilters = query.trim().length > 0 || status !== "all";

  const noMatchDescription = query.trim()
    ? `No investigations match “${query.trim()}”.`
    : status !== "all"
      ? `No investigations are currently ${STATUS_FILTER_OPTIONS.find((o) => o.value === status)?.label.toLowerCase()}.`
      : undefined;

  return (
    <PageContainer>
      <PageHeader
        title="Investigations"
        description="Every line of inquiry, with its area, status and findings, in one place."
      />

      {error && <ErrorState title="Investigations unavailable" description="Could not load your investigations." detail={error} action={<Button onClick={() => void refresh()}>Retry</Button>} />}

      <InvestigationsToolbar
        query={query}
        onQueryChange={setQuery}
        status={status}
        onStatusChange={setStatus}
        sort={sort}
        onSortChange={setSort}
      />

      <p aria-live="polite" className="mb-4 text-meta text-ink3">
        {loading
          ? "Loading investigations…"
          : `${filtered.length} ${filtered.length === 1 ? "investigation" : "investigations"}`}
      </p>

      <InvestigationList
        investigations={filtered}
        loading={loading}
        savedIds={savedIds}
        onToggleSave={toggleSaved}
        origin="investigations"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={() => {
          setQuery("");
          setStatus("all");
        }}
        noMatchDescription={noMatchDescription}
      />
    </PageContainer>
  );
}
