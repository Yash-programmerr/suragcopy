"use client";

import * as React from "react";
import type { Investigation } from "@/features/overview/types";
import { investigationApi, toInvestigation } from "@/lib/api/domain";

export function useInvestigations() {
  const [investigations, setInvestigations] = React.useState<Investigation[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const refresh = React.useCallback(async () => {
    try {
      const records = await investigationApi.list();
      setInvestigations(records.map(toInvestigation));
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load investigations.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => { void refresh(); }, [refresh]);
  return { investigations, loading, error, refresh };
}
