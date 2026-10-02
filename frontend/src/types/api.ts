/**
 * Shared TypeScript types describing backend API responses.
 *
 * These should stay in sync with backend/app/schemas and, once the
 * contracts/ directory is finalized in a later phase, ideally be
 * generated from it rather than hand-maintained.
 */

export interface HealthResponse {
  status: string;
  service: string;
  environment: string;
  version: string;
}
