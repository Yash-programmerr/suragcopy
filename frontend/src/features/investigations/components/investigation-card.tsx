import Link from "next/link";
import { Bookmark } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { IconButton } from "@/components/ui/icon-button";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { INVESTIGATION_STATUS, relativeTime } from "@/features/overview/components/investigation-status";
import { InvestigationThumb } from "@/features/overview/components/investigation-thumb";
import type { Investigation } from "@/features/overview/types";
import { analyzeHrefForInvestigation, type AnalyzeOrigin } from "@/lib/analyze-route";

/**
 * The shared investigation representation for /investigations and /saved.
 *
 * The title is a "stretched link" — its `::after` covers the whole card, so
 * the card has one clear destination and a single extra tab stop, rather
 * than making the entire row an (inaccessible) button. The save toggle is a
 * real, independently focusable button placed above that overlay.
 *
 * There is no investigation-detail screen yet (Phase 2B-2 scope), so this
 * currently opens Analyze with the investigation's id and this list as the
 * origin — a clearly temporary destination until the real detail view
 * exists, but one Analyze can show full context for and return from.
 */
export function InvestigationCard({
  investigation,
  saved,
  onToggleSave,
  origin,
}: {
  investigation: Investigation;
  saved: boolean;
  onToggleSave: (id: string) => void;
  /** Which list this card lives in, so Analyze knows where "back" goes. */
  origin: AnalyzeOrigin;
}) {
  const status = INVESTIGATION_STATUS[investigation.status];
  const href = analyzeHrefForInvestigation(investigation.id, origin);

  return (
    <Card interactive className="relative p-4">
      <div className="flex items-start gap-4">
        <InvestigationThumb size="md" className="mt-0.5" />

        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <Link href={href} className="focus-ring rounded-control text-label text-ink after:absolute after:inset-0">
                {investigation.name}
              </Link>
              <p className="mt-0.5 truncate text-meta text-ink3">{investigation.query}</p>
            </div>

            <IconButton
              label={saved ? "Remove from saved" : "Save investigation"}
              aria-pressed={saved}
              size="sm"
              className="relative z-10 shrink-0"
              onClick={() => onToggleSave(investigation.id)}
            >
              <Bookmark fill={saved ? "currentColor" : "none"} />
            </IconButton>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5">
            <StatusIndicator status={status.indicator} label={status.label} />
            {investigation.findingCount > 0 && <Badge tone="neutral">{investigation.findingCount} findings</Badge>}
            <span className="truncate text-meta text-ink3">{investigation.aoi}</span>
            <span className="hidden text-meta text-ink3 sm:inline">{investigation.sensor}</span>
            <span className="hidden text-meta text-ink3 md:inline">{investigation.dateRange}</span>
            <span className="ml-auto shrink-0 text-micro text-ink3">{relativeTime(investigation.updatedMinsAgo)}</span>
          </div>
        </div>
      </div>
    </Card>
  );
}
