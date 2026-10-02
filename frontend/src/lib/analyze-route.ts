/**
 * Single source of truth for the Analyze URL shape.
 *
 * Every page that can hand a query or an investigation off to /analyze
 * (Overview, Investigations, Saved) builds its href through these
 * functions, and /analyze reads it back through `useAnalysisContext`
 * (features/analyze/hooks/use-analysis-context.ts). Keeping both ends
 * here avoids three pages quietly drifting into three URL shapes.
 *
 * URL shape is deliberately small — an investigation id and a one-word
 * origin, never a serialized object — so the investigation's full detail
 * is loaded from the investigations API by id, not carried in the URL.
 */

export type AnalyzeOrigin = "overview" | "investigations" | "saved";

export const ANALYZE_ORIGINS: Record<AnalyzeOrigin, { href: string; label: string }> = {
  overview: { href: "/", label: "Overview" },
  investigations: { href: "/investigations", label: "Investigations" },
  saved: { href: "/saved", label: "Saved" },
};

export function isAnalyzeOrigin(value: string | null): value is AnalyzeOrigin {
  return value === "overview" || value === "investigations" || value === "saved";
}

/** Overview quick-start / example chips: a free-text query, no investigation. */
export function analyzeHrefForQuery(query: string): string {
  const q = query.trim();
  return q ? `/analyze?q=${encodeURIComponent(q)}` : "/analyze";
}

/** Investigations / Saved cards: hand off by id, plus where the click came from. */
export function analyzeHrefForInvestigation(investigationId: string, origin: AnalyzeOrigin): string {
  const params = new URLSearchParams({ inv: investigationId, from: origin });
  return `/analyze?${params.toString()}`;
}
