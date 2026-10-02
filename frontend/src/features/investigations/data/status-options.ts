import { INVESTIGATION_STATUS } from "@/features/overview/components/investigation-status";
import type { InvestigationStatus } from "@/features/overview/types";

export type StatusFilter = InvestigationStatus | "all";

/** Labels come from the same map the status dot/badge uses — one vocabulary. */
export const STATUS_FILTER_OPTIONS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All statuses" },
  ...(Object.keys(INVESTIGATION_STATUS) as InvestigationStatus[]).map((status) => ({
    value: status,
    label: INVESTIGATION_STATUS[status].label,
  })),
];
