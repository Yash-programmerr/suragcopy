"use client";

import * as React from "react";
import Link from "next/link";

import { PageContainer, PageHeader } from "@/components/shell/page";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { useInvestigations } from "@/features/investigations/hooks/use-investigations";
import { analysisApi, type AnalysisRecord, type CandidateRecord } from "@/lib/api/domain";
import { analyzeHrefForInvestigation } from "@/lib/analyze-route";

interface ResultRow { investigationId: string; investigationName: string; run: AnalysisRecord; candidates: CandidateRecord[] }

export default function ResultsPage() {
  const { investigations, loading: investigationsLoading, error: investigationError } = useInvestigations();
  const [rows, setRows] = React.useState<ResultRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");

  React.useEffect(() => {
    if (investigationsLoading) return;
    let active = true;
    setLoading(true);
    Promise.all(investigations.map(async (investigation) => {
      const runs = (await analysisApi.runs(investigation.id)).filter((run) => run.status === "completed");
      return Promise.all(runs.map(async (run) => ({ investigationId: investigation.id, investigationName: investigation.name, run, candidates: await analysisApi.candidates(run.id) })));
    })).then((groups) => { if (active) { setRows(groups.flat()); setError(""); } })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : "Could not load results."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [investigations, investigationsLoading]);

  return (
    <PageContainer>
      <PageHeader title="Results" description="Completed experimental analyses and their reviewable evidence." />
      {(error || investigationError) && <ErrorState title="Results unavailable" detail={error || investigationError || undefined} />}
      {loading && <p className="text-body text-ink3">Loading results…</p>}
      {!loading && !rows.length && <EmptyState title="No results yet" description="Ingest two Sentinel-2 scenes and run an investigation to generate candidates." />}
      <div className="space-y-4">
        {rows.map((item) => <Card key={item.run.id} className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div><h2 className="text-subhead text-ink">{item.investigationName}</h2><p className="mt-1 text-meta text-ink3">{item.candidates.length} experimental candidates · {Math.round((item.run.valid_fraction ?? 0) * 100)}% valid AOI coverage</p></div>
            <Link href={analyzeHrefForInvestigation(item.investigationId, "investigations")} className="focus-ring rounded-control border border-accent px-3 py-2 text-label text-accent">Review evidence</Link>
          </div>
          {item.candidates.length > 0 && <p className="mt-4 text-meta text-ink2">Highest change index {item.candidates[0].change_score.toFixed(2)} · {item.candidates.filter((candidate) => candidate.review_status === "confirm").length} confirmed · {item.candidates.filter((candidate) => candidate.review_status === "reject").length} rejected</p>}
        </Card>)}
      </div>
    </PageContainer>
  );
}
