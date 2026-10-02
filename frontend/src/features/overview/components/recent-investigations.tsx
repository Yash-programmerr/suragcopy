"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, ChevronRight, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { SectionHeader } from "@/components/ui/section-header";
import { StatusIndicator } from "@/components/ui/status-indicator";

import type { Investigation } from "../types";
import { INVESTIGATION_STATUS, relativeTime } from "./investigation-status";
import { InvestigationThumb } from "./investigation-thumb";

const VISIBLE = 5;

export function RecentInvestigations({ investigations, onNewAnalysis }: { investigations: Investigation[]; onNewAnalysis: () => void }) {
  const router = useRouter();
  const items = investigations.slice(0, VISIBLE);

  return (
    <section aria-labelledby="recent-h" className="pb-8">
      <SectionHeader
        title="Recent investigations"
        level={2}
        className="mb-4 [&_h2]:text-subhead"
        actions={
          <Button variant="ghost" size="sm" onClick={onNewAnalysis} trailingIcon={<ArrowRight className="size-3.5" />}>
            New analysis
          </Button>
        }
      />

      {items.length === 0 ? (
        <Card className="bg-surface/80 backdrop-blur-sm">
          <EmptyState
            visual={<ShieldCheck className="size-8" strokeWidth={1.25} />}
            title="No investigations yet"
            description="Your first analysis will appear here, with its area, date range and evidence."
            action={
              <Button variant="secondary" onClick={onNewAnalysis}>
                Start an analysis
              </Button>
            }
          />
        </Card>
      ) : (
        <Card className="divide-y divide-line overflow-hidden">
          {items.map((inv) => {
            const status = INVESTIGATION_STATUS[inv.status];
            return (
              <button
                key={inv.id}
                type="button"
                onClick={() => router.push("/investigations")}
                className="focus-ring-inset flex w-full items-center gap-4 px-4 py-3.5 text-left transition-colors duration-150 ease-out hover:bg-raised/50"
              >
                <InvestigationThumb />

                <div className="min-w-0 flex-1">
                  <p className="truncate text-label text-ink">{inv.name}</p>
                  <p className="mt-0.5 truncate text-meta text-ink3">{inv.query}</p>
                </div>

                <div className="hidden shrink-0 flex-col items-end gap-0.5 text-right sm:flex">
                  <span className="text-meta text-ink2">{inv.dateRange}</span>
                  <span className="text-micro text-ink3">{inv.sensor}</span>
                </div>

                <div className="hidden shrink-0 items-center gap-3 md:flex">
                  {inv.findingCount > 0 && <Badge tone="neutral">{inv.findingCount} findings</Badge>}
                  <StatusIndicator status={status.indicator} label={status.label} className="w-[92px]" />
                </div>

                <div className="flex shrink-0 flex-col items-end gap-1 sm:hidden">
                  <StatusIndicator status={status.indicator} label={status.label} hideLabelOnSmall />
                </div>

                <span className="hidden shrink-0 text-micro text-ink3 lg:inline">{relativeTime(inv.updatedMinsAgo)}</span>
                <ChevronRight aria-hidden className="hidden size-4 shrink-0 text-ink3 sm:block" />
              </button>
            );
          })}
        </Card>
      )}
    </section>
  );
}
