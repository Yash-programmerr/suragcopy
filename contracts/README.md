# Contracts

This directory is where shared API/data contracts between the
frontend, backend, and the satellite/AI intelligence components
(built by other team members) will live once finalized.

**Phase 1 status: placeholders only.** No fields are finalized yet.
Each file below documents the *concept* of the contract and the rough
shape it is expected to take, so later phases have a starting point
and a stable location to build from.

## Planned contracts

| File | Purpose |
|---|---|
| `analysis_request.md` | What a user/analyst submits to start an analysis (e.g. an AOI + parameters). |
| `candidate.md` | A candidate detection/object produced by the AI pipeline, before review. |
| `prediction.md` | A model prediction/score attached to a candidate. |
| `review.md` | An analyst's decision on a candidate (accept/reject/notes). |
| `provenance.md` | The audit trail of data/model sources behind a result. |

## Ground rules for this phase

- Do not invent detailed field lists yet — that happens in a dedicated
  contracts-definition phase, in coordination with the ingestion/AI
  team.
- Backend Pydantic schemas (`backend/app/schemas/`) and frontend types
  (`frontend/src/types/`) should eventually be generated from or kept
  in lock-step with these contracts.
- Treat any contract change as a cross-team, versioned change once
  other components depend on it.
