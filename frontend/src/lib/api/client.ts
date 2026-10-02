/**
 * Central HTTP client for all backend communication.
 *
 * Nothing else in the app should call `fetch` against the backend
 * directly. Feature-specific modules (health.ts today; later
 * analyses.ts, jobs.ts, results.ts, reviews.ts, provenance.ts,
 * exports.ts) should be built on top of `apiFetch` so behavior like
 * base URL, headers, and error handling stays in one place.
 */

import { env } from "@/lib/config/env";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly path: string,
    public readonly detail?: unknown
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function apiFetch<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  const url = `${env.apiBaseUrl}${path}`;

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
    });
  } catch (cause) {
    throw new ApiError(
      `Network error while reaching ${path}`,
      0,
      path
    );
  }

  if (!response.ok) {
    const detail: unknown = await response.json().catch(() => null);
    if (response.status === 401 && !path.startsWith("/api/v1/auth/") && typeof window !== "undefined" && window.location.pathname !== "/login") {
      const current = `${window.location.pathname}${window.location.search}`;
      window.location.replace(`/login?next=${encodeURIComponent(current)}`);
    }
    throw new ApiError(
      `Request to ${path} failed with status ${response.status}`,
      response.status,
      path,
      detail
    );
  }

  return (await response.json()) as T;
}
