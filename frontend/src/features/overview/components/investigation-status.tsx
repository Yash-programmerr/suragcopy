import type { Status as IndicatorStatus } from "@/components/ui/status-indicator";

import type { InvestigationStatus } from "../types";

/**
 * Maps an investigation's lifecycle status onto the existing
 * <StatusIndicator> vocabulary, so Overview never introduces a parallel
 * status/color system. "Running" is the only status that pulses.
 */
export const INVESTIGATION_STATUS: Record<InvestigationStatus, { indicator: IndicatorStatus; label: string }> = {
  draft: { indicator: "idle", label: "Draft" },
  ready: { indicator: "ok", label: "Ready" },
  running: { indicator: "live", label: "Running" },
  completed: { indicator: "ok", label: "Completed" },
  failed: { indicator: "danger", label: "Failed" },
};

/** "12 minutes ago" / "3 days ago", derived from a stated minutes-ago value. */
export function relativeTime(minsAgo: number): string {
  if (minsAgo < 1) return "just now";
  if (minsAgo < 60) return `${Math.round(minsAgo)} min ago`;
  const hours = minsAgo / 60;
  if (hours < 24) return `${Math.round(hours)} ${Math.round(hours) === 1 ? "hour" : "hours"} ago`;
  const days = hours / 24;
  return `${Math.round(days)} ${Math.round(days) === 1 ? "day" : "days"} ago`;
}
