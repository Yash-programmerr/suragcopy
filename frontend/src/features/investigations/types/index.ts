/**
 * The Investigations and Saved features intentionally do not define their
 * own Investigation model. Phase 2B-1 already established it on Overview;
 * this just re-exports it so feature-local imports read naturally
 * (`@/features/investigations/types`) without a second source of truth.
 */
export type { Investigation, InvestigationStatus, ProcessingJob } from "@/features/overview/types";
