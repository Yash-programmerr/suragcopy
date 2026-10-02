"use client";

import { useCallback, useEffect, useState } from "react";

import { getHealth } from "@/lib/api/health";
import type { HealthResponse } from "@/types/api";

export type HealthState =
  | { status: "loading" }
  | { status: "success"; data: HealthResponse; checkedAt: Date }
  | { status: "error"; message: string; checkedAt: Date };

/**
 * Polls the Phase 1 health endpoint through the existing API client
 * (`lib/api/health`). Nothing here touches `fetch` directly.
 */
export function useBackendHealth(intervalMs = 30_000) {
  const [state, setState] = useState<HealthState>({ status: "loading" });

  const check = useCallback(async () => {
    try {
      const data = await getHealth();
      setState({ status: "success", data, checkedAt: new Date() });
    } catch (error: unknown) {
      setState({ status: "error", message: error instanceof Error ? error.message : "Unknown error", checkedAt: new Date() });
    }
  }, []);

  useEffect(() => {
    void check();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void check();
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [check, intervalMs]);

  return { state, refresh: check };
}
