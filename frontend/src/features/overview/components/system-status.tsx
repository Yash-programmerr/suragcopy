"use client";

import { Card } from "@/components/ui/card";
import { SectionHeader } from "@/components/ui/section-header";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Tooltip } from "@/components/ui/tooltip";
import { useBackendHealth } from "@/lib/hooks/use-backend-health";

export function SystemStatus() {
  const { state } = useBackendHealth();

  return (
    <section aria-labelledby="status-h" className="pb-16">
      <SectionHeader title="System status" level={2} className="mb-4 [&_h2]:text-subhead" />
      <Card className="flex flex-wrap items-center gap-x-8 gap-y-3 px-4 py-3.5">
        {state.status === "loading" && <Skeleton className="h-4 w-40" />}
        {state.status === "success" && (
          <Tooltip content={`v${state.data.version} · ${state.data.environment}`}>
            <span tabIndex={0} className="focus-ring rounded-control">
              <StatusIndicator status="live" label="Backend connected" />
            </span>
          </Tooltip>
        )}
        {state.status === "error" && (
          <Tooltip content={state.message}>
            <span tabIndex={0} className="focus-ring rounded-control">
              <StatusIndicator status="danger" label="Backend unreachable" />
            </span>
          </Tooltip>
        )}

        {state.status !== "loading" && (
          <span className="ml-auto text-micro text-ink3">Checked {state.checkedAt.toISOString().slice(11, 19)} UTC</span>
        )}
      </Card>
    </section>
  );
}
