/**
 * Central place for reading environment configuration.
 *
 * Nothing in the app should read `process.env` directly outside this
 * file — that keeps env access typed, defaulted, and easy to extend
 * as later phases add more config (auth, feature flags, etc).
 */

export const env = {
  /** Base URL of the FastAPI backend, including protocol and port. */
  apiBaseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? "/local-api",
} as const;
