import type { Investigation } from "@/features/overview/types";

import type { StatusFilter } from "../data/status-options";

export type SortKey = "updated" | "newest" | "oldest" | "findings";

export const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: "updated", label: "Recently updated" },
  { value: "newest", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "findings", label: "Findings" },
];

/** Matches title, query, AOI and sensor — the fields an analyst would search by. */
export function matchesQuery(investigation: Investigation, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [investigation.name, investigation.query, investigation.aoi, investigation.sensor].some((field) =>
    field.toLowerCase().includes(q)
  );
}

export function matchesStatus(investigation: Investigation, status: StatusFilter): boolean {
  return status === "all" || investigation.status === status;
}

export function sortInvestigations(list: Investigation[], sort: SortKey): Investigation[] {
  const copy = [...list];
  switch (sort) {
    case "updated":
      return copy.sort((a, b) => a.updatedMinsAgo - b.updatedMinsAgo);
    case "newest":
      return copy.sort((a, b) => a.createdMinsAgo - b.createdMinsAgo);
    case "oldest":
      return copy.sort((a, b) => b.createdMinsAgo - a.createdMinsAgo);
    case "findings":
      return copy.sort((a, b) => b.findingCount - a.findingCount);
    default:
      return copy;
  }
}
