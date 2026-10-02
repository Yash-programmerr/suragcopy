# Architecture Overview — Phase 1 (Foundation)

## Purpose

This document records the key architectural decisions made while
building the Phase 1 foundation, so later phases (and other team
members) understand *why* the project is shaped the way it is.

## High-level layout

```
frontend/   Next.js + TypeScript + Tailwind app
backend/    FastAPI + Pydantic app
contracts/  Shared API/data contract docs (placeholders for now)
tests/      Root-level space for future cross-cutting/integration tests
docs/       Project documentation
```

The frontend and backend are independently runnable and communicate
only over HTTP, through a single typed API client on the frontend
side. There is no shared build step between them in this phase.

## Backend: layered architecture

```
app/
├── api/         Route definitions only — no business logic
├── schemas/     Pydantic request/response models
├── services/    Business logic, orchestration
├── repositories/ Data access (the only layer touching the DB session)
├── models/      SQLAlchemy ORM models (Base only, for now)
├── core/        Cross-cutting: config, database, logging, errors
└── main.py      Application factory / entry point
```

**Why layered this way:** routes should stay thin so they're easy to
version and test; services hold logic so it's reusable outside HTTP
(e.g. from background jobs later); repositories isolate persistence so
the database can evolve (adding PostGIS/pgvector, or even changing ORM
patterns) without rewriting business logic.

**Why an application factory (`create_app()`):** makes the app
trivially testable (`tests/conftest.py` builds a fresh app per test)
and keeps startup logic (logging, middleware, routers) in one
explicit place instead of import-time side effects.

## Configuration

All environment variables are read through a single Pydantic
`Settings` class (`app/core/config.py`), cached via `get_settings()`.
Nothing else in the backend should call `os.environ` directly. This
keeps config typed, defaulted, and easy to extend as later phases add
more settings (auth secrets, model endpoints, storage buckets, etc).

The frontend mirrors this pattern with `src/lib/config/env.ts` — the
one place that reads `process.env`.

## Database

Only the *connection architecture* is established in this phase:
an async SQLAlchemy engine/session factory and a `Base` declarative
class for future models to inherit from
(`app/core/database.py`). No production schema, migrations, or ORM
models are defined yet — that is explicitly out of scope for Phase 1.

The connection string format anticipates PostGIS (spatial columns) and
pgvector (embedding columns) extensions being added to the same
PostgreSQL database in later phases; `postgis_enabled` /
`pgvector_enabled` config flags exist as placeholders only and are not
wired to any behavior yet. Redis/Celery URLs are similarly present in
config as placeholders for the future job system, with no job code
implemented in this phase.

## API versioning

All routes are mounted under `/api/v1` via `app/api/v1/router.py`,
which aggregates sub-routers (currently just `health`). Future
resource areas (analyses, jobs, results, reviews, provenance, exports)
should each get their own router module under `app/api/v1/` and be
included in `router.py`, so `main.py` never needs to change as the API
grows.

## Error handling

`app/core/errors.py` defines a small typed exception hierarchy
(`AppError` and subclasses) plus global FastAPI exception handlers, so
future services raise typed errors (`NotFoundError`,
`ValidationAppError`, etc.) that map to consistent JSON error
responses, instead of each route handling errors ad hoc.

## Frontend: API communication

The frontend never calls `fetch` against the backend directly from
components. Instead:

- `src/lib/api/client.ts` — a single low-level `apiFetch<T>()` wrapper
  handling base URL, headers, and error normalization (`ApiError`).
- `src/lib/api/health.ts` — a thin, typed module per backend resource
  area, built on top of `apiFetch`. Future modules
  (`analyses.ts`, `jobs.ts`, `results.ts`, `reviews.ts`,
  `provenance.ts`, `exports.ts`) follow the same pattern.
- `src/types/api.ts` — shared TypeScript types mirroring backend
  schemas, ideally generated from `contracts/` once those are
  finalized.

This means adding a new backend resource area only requires adding a
new module under `src/lib/api/` and matching types — no restructuring.

## Explicitly deferred to later phases

- Authentication (login, JWT, sessions, middleware)
- AI/satellite processing, embeddings, change detection
- Background job execution (Celery workers, task definitions)
- Full production database schema and migrations
- Final visual design / UI system
- Finalized contract field definitions
