/**
 * Types for the Overview dashboard.
 *
 * View types adapted from the Investigations and Jobs APIs.
 */

export type InvestigationStatus = "draft" | "ready" | "running" | "completed" | "failed";

export interface Investigation {
  id: string;
  /** Short, human-assigned name — not the raw query. */
  name: string;
  /** The natural-language query that started this investigation. */
  query: string;
  /** Area of interest, summarized in the analyst's own words. */
  aoi: string;
  dateRange: string;
  sensor: string;
  status: InvestigationStatus;
  findingCount: number;
  /** Minutes since last update, for relative-time display. */
  updatedMinsAgo: number;
  /** Minutes since the investigation was first created. Always >= updatedMinsAgo. */
  createdMinsAgo: number;
}

export interface ProcessingJob {
  id: string;
  /** Refers back to an Investigation.id. */
  investigationId: string;
  name: string;
  stage: string;
  progress: number;
  updatedMinsAgo: number;
}

