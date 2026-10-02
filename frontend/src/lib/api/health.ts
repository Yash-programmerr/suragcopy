/**
 * API service module for the health endpoint.
 *
 * This is the pattern future modules should follow: a thin,
 * typed wrapper around `apiFetch` for one backend resource area.
 */

import { apiFetch } from "@/lib/api/client";
import type { HealthResponse } from "@/types/api";

export async function getHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/api/v1/health");
}
