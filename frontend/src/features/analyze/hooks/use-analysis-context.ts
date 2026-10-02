"use client";

import * as React from "react";

import { useSearchParams } from "next/navigation";

import { investigationApi, toInvestigation, type InvestigationRecord } from "@/lib/api/domain";
import type { Investigation } from "@/features/overview/types";
import { ANALYZE_ORIGINS, isAnalyzeOrigin, type AnalyzeOrigin } from "@/lib/analyze-route";

export interface AnalysisContext {
  /** The query text to show in the workspace — from the investigation if one resolved, else the raw `q` param. */
  query: string;
  /** The resolved investigation, or `null` when there's no `inv` param (a plain query, or no params at all). */
  investigation: Investigation | null;
  record: InvestigationRecord | null;
  setInvestigationRecord: (record: InvestigationRecord) => void;
  /** `inv` was present but the API could not resolve it. */
  investigationMissing: boolean;
  /** Where the analyst came from, when known — drives the back link and breadcrumb. */
  origin: AnalyzeOrigin | null;
  /** Ready-made back link for the page that opened this analysis, when one is known. */
  back: { href: string; label: string } | null;
}

/**
 * The one place that turns /analyze's URL into what the workspace needs.
 * Overview, Investigations and Saved all hand off through `lib/analyze-route`;
 * this is the matching read side, so there is exactly one query/state
 * implementation instead of one per caller.
 */
export function useAnalysisContext(): AnalysisContext {
  const params = useSearchParams();

  const invId = params.get("inv");
  const [investigation, setInvestigation] = React.useState<Investigation | null>(null);
  const [record, setRecord] = React.useState<InvestigationRecord | null>(null);
  const [investigationMissing, setInvestigationMissing] = React.useState(false);
  const setInvestigationRecord = React.useCallback((row: InvestigationRecord) => {
    setRecord(row);
    setInvestigation(toInvestigation(row));
  }, []);
  React.useEffect(() => {
    if (!invId) { setInvestigation(null); setRecord(null); setInvestigationMissing(false); return; }
    let active = true;
    investigationApi.get(invId).then((row) => {
      if (active) { setInvestigationRecord(row); setInvestigationMissing(false); }
    }).catch(() => { if (active) { setRecord(null); setInvestigation(null); setInvestigationMissing(true); } });
    return () => { active = false; };
  }, [invId, setInvestigationRecord]);

  const fromParam = params.get("from");
  const origin = isAnalyzeOrigin(fromParam) ? fromParam : null;

  // An investigation implies where it lives even without ?from= (e.g. a
  // shared /analyze?inv= link); a plain query only gets a back link when
  // the origin was actually carried over.
  const effectiveOrigin: AnalyzeOrigin | null = origin ?? (investigation ? "investigations" : null);
  const back = effectiveOrigin ? ANALYZE_ORIGINS[effectiveOrigin] : null;

  const query = investigation ? investigation.query : params.get("q") ?? "";

  return { query, investigation, record, setInvestigationRecord, investigationMissing, origin: effectiveOrigin, back };
}
