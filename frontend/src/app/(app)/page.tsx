"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Crosshair, FileDown, FileSearch, GitCompareArrows, Search } from "lucide-react";

import { PageContainer } from "@/components/shell/page";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/error-state";
import { SearchInput } from "@/components/ui/input";
import { RecentInvestigations } from "@/features/overview/components/recent-investigations";
import { SystemStatus } from "@/features/overview/components/system-status";
import { useInvestigations } from "@/features/investigations/hooks/use-investigations";
import { analyzeHrefForQuery } from "@/lib/analyze-route";

const WORKFLOW = [
  { icon: Search, label: "Search", detail: "Describe it in plain language" },
  { icon: Crosshair, label: "Define area", detail: "Draw or import a boundary" },
  { icon: GitCompareArrows, label: "Detect change", detail: "Compare acquisitions over time" },
  { icon: FileSearch, label: "Review evidence", detail: "Before and after, side by side" },
  { icon: FileDown, label: "Export", detail: "Findings with full provenance" },
];

export default function OverviewPage() {
  const router = useRouter();
  const { investigations, error, refresh } = useInvestigations();
  const [query, setQuery] = React.useState("");

  const go = (q: string) => router.push(analyzeHrefForQuery(q));

  return (
    <div className="relative min-h-full overflow-hidden">
      <div className="relative">
        <PageContainer wide className="relative md:px-12">
        <section className="pb-10 pt-10 md:pb-28 md:pt-24">
          <h1 className="max-w-[13ch] text-display text-ink">Find what changed on the ground.</h1>
          <p className="mt-6 max-w-[46ch] text-body-lg text-ink2">
            Search satellite imagery in plain language, mark an area, and review the evidence behind every finding.
          </p>

          <form
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              go(query);
            }}
            className="mt-10 flex max-w-2xl flex-col gap-3 sm:flex-row"
          >
            <SearchInput
              size="lg"
              label="Describe what to find in satellite imagery"
              placeholder="Describe what to find"
              value={query}
              onValueChange={setQuery}
              className="flex-1"
            />
            <Button type="submit" variant="primary" size="lg" className="h-14 px-7 text-body-lg">
              Analyze
            </Button>
          </form>

        </section>
        </PageContainer>
      </div>

      <PageContainer wide className="relative pt-0 md:px-12 md:pt-0">
        {/* The workflow is a real sequence, so it is drawn as one: nodes on a single line. */}
        <section aria-labelledby="workflow-h" className="pb-16">
          <h2 id="workflow-h" className="sr-only">How an investigation works</h2>
          <ol className="relative grid gap-6 sm:grid-cols-5 sm:gap-0">
            <span aria-hidden className="absolute left-0 right-0 top-[19px] hidden h-px bg-line-strong sm:block" />
            {WORKFLOW.map(({ icon: Icon, label, detail }, i) => (
              <li key={label} className="relative flex items-start gap-4 sm:flex-col sm:gap-5 sm:pr-6">
                <span className="relative z-10 flex size-10 shrink-0 items-center justify-center rounded-full border border-line-strong bg-canvas text-ink2">
                  <Icon aria-hidden className="size-[18px]" strokeWidth={1.6} />
                </span>
                <div>
                  <p className="text-label text-ink">
                    <span className="sr-only">Step {i + 1}: </span>
                    {label}
                  </p>
                  <p className="mt-1 max-w-[22ch] text-meta text-ink3">{detail}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        {error ? (
          <ErrorState title="Investigations unavailable" description="Could not load your investigations." detail={error} action={<Button onClick={() => void refresh()}>Retry</Button>} />
        ) : (
          <RecentInvestigations investigations={investigations} onNewAnalysis={() => router.push("/projects")} />
        )}
        <SystemStatus />
      </PageContainer>
    </div>
  );
}
