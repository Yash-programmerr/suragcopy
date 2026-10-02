# Root-level tests

This directory is reserved for future **cross-cutting / integration**
tests that exercise the frontend and backend together (e.g. end-to-end
tests once there is real UI and API surface to test against).

For Phase 1, all tests are unit/integration tests scoped to a single
app and live alongside that app:

- Backend tests: `backend/tests/`
- Frontend tests: none yet (no frontend test runner is configured in
  this phase — adding one, e.g. Vitest/Playwright, is left to a later
  phase once there is meaningful UI behavior to test).
