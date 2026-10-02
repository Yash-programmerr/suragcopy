# Planned architecture: implementation audit and roadmap

Audit date: 2026-09-28. Scope: the `surag` directory in this workspace, compared with the architecture supplied in the conversation. This is a source inspection plus the verification listed below, not a deployed-system audit. No application source was changed.

## Assessment

The repository is at the foundation and interactive UI prototype stage. The reusable frontend shell is substantially developed. The backend has application infrastructure and a health endpoint. No real satellite analysis workflow is implemented end to end.

The README describes this as a platform repository intended to integrate with a separate ingestion/AI codebase. That separate codebase is not present in this workspace. “Missing” below means absent from this inspected repository, not necessarily unbuilt by another team.

A precise completion percentage would be misleading without agreed feature weights and acceptance criteria. The tangible baseline is: eight application page routes, one custom backend endpoint, zero domain database models, eight foundation backend tests, and zero complete real-data analysis workflows. Route and component counts do not measure scientific capability.

## Developed versus remaining

| Planned area | Verified implementation | Remaining |
|---|---|---|
| Presentation foundation | Next.js, TypeScript, Tailwind, design tokens, reusable UI components, responsive shell, navigation, command palette, loading/error/empty states | Feature-specific integration and automated browser tests |
| Dashboard | Overview, investigation cards, processing card, query navigation | Replace hardcoded investigations, scores, findings, and progress with persisted API data |
| Investigations / saved | Client-side search, status filtering, sorting, URL handoff to Analyze, localStorage bookmarks | Database-backed projects/investigations, ownership, real timestamps, shared persistence |
| Map / AOI / timeline / layers | Workspace layout, SVG contours, pointer coordinate conversion, month ticks, controls | MapLibre dependency and implementation, real map interactions, draw/import/edit/save AOIs, imagery layers, acquisition selection |
| Analysis / search | Query input and date/sensor selectors | Query interpretation/retrieval, request validation, submission, execution; Run analysis is disabled |
| FastAPI | Application factory, versioned router, CORS, settings, logging, typed exceptions, health schema/service | Auth, users, projects, AOIs, scenes, analyses, jobs, discovery/retrieval, candidates, reviews, feedback, provenance, exports, evaluation APIs |
| PostgreSQL | Lazy async SQLAlchemy engine/session factory and declarative Base | Database provisioning, domain models, migrations, transactions, constraints, actual DB-backed routes |
| PostGIS / pgvector | Configuration flags and comments | Enabled extensions, spatial/vector columns, index definitions, queries and tests |
| Redis / Celery / workers | URL configuration placeholders | Dependencies, broker setup, workers, tasks, durable job states, progress, retries, recovery and CPU/GPU routing |
| Acquisition / ingestion | No implementation found | Source adapters, upload/import, validation, metadata extraction, deduplication, catalog, incremental ingestion |
| Object storage | No implementation found | Storage abstraction, raw/derived asset organization, checksums, authorization, lifecycle and downloads |
| Geospatial pipeline | No implementation found | Sensor-specific preprocessing, harmonization, spatial/temporal alignment, feature extraction, quality reporting |
| AI / intelligence | No implementation found | Classification/segmentation, change detection, embeddings, retrieval, clustering, candidate generation and ranking |
| Analyst review | Empty evidence tabs and Results placeholder | Real before/after evidence, ranked queue, confirm/reject workflow, review persistence, audit events and feedback |
| Results / provenance / export | Concept-only contract documents | Geospatial result processing, lineage records, statistics, downloadable artifacts and reports |
| Evaluation / operations | Eight backend foundation tests; frontend lint/typecheck/build scripts | Model evaluation, integration/E2E tests, CI, deployment configuration, dependency readiness, monitoring and backups |

## Source evidence

- `backend/app/api/v1/router.py:14`: only the health router is registered.
- `backend/app/api/v1/health.py:11`: the custom application route is `GET /api/v1/health`.
- `backend/app/services/health_service.py:20`: returns configured service information; does not probe database, Redis, storage or workers.
- `backend/app/core/database.py:28`: empty declarative Base; `get_db_session` is not used by an endpoint.
- `backend/app/models/__init__.py`: exports Base only. `repositories/base.py` only holds a session.
- `backend/app/core/config.py:45`: PostGIS, pgvector and queue settings are explicitly placeholders.
- `frontend/package.json`: no MapLibre dependency. `backend/requirements.txt`: no queue, geospatial, storage or ML packages.
- `frontend/src/components/geo/map-surface.tsx`: synthetic SVG terrain/graticule, not geographic imagery.
- `frontend/src/app/(app)/analyze/page.tsx:61`: drawing/measurement/layer controls display a coming-later toast. Line 118 permanently disables Run analysis.
- `frontend/src/features/overview/data/mock.ts:13`: eight hardcoded investigations. Line 120 defines a hardcoded processing job.
- `frontend/src/features/saved/hooks/use-saved.ts:10`: bookmarks are read from browser localStorage.
- `frontend/src/app/(app)/results/page.tsx:9`: renders PlaceholderPage.
- `frontend/src/lib/api/health.ts`: the only implemented resource client beyond the generic HTTP wrapper.
- `contracts/README.md:7`: contracts are placeholders; scenes/assets/jobs/embeddings also need contracts.

Some documentation is stale: `docs/phase-2a.md` says Investigations/Saved are placeholders and Phase 2B is not started, but their current code implements mock-backed interactions labelled Phase 2B-2. Use source behavior for progress tracking.

## Verification performed

| Check | Result |
|---|---|
| `npm.cmd run typecheck` | Passed |
| `npm.cmd run lint` | Passed; no ESLint warnings/errors |
| `npm.cmd run build` | Passed; production pages compiled and prerendered |
| Backend `.venv/Scripts/python.exe -m pytest -q` | Could not start: pytest missing |
| Backend dependency presence | Existing Python 3.14.4 virtual environment also lacks FastAPI, pydantic-settings, SQLAlchemy, asyncpg and httpx |
| Backend test inventory | Eight tests for config, app creation/docs and health; none exercise persistence or satellite processing |

No browser interaction session, actual DB connection, satellite download or model run was tested. The frontend checks validate compilation, not functional satellite analysis. A supported Python/dependency combination must be selected and installed before claiming backend runtime health; compatibility with the existing older dependency pins was not tested.

## Architecture adjustments before implementation

1. **Store raw assets during ingestion.** Object storage belongs alongside acquisition and processing, not only at the final results stage. The database tracks metadata and asset references; workers read/write imagery through storage.
2. **Track provenance from the first step.** Capture source identity/checksum, acquisition metadata, processing parameters and code/model versions as operations happen. Append analyst decisions later. Final export assembles existing lineage.
3. **Make satellite providers sibling adapters.** Sentinel-1, Sentinel-2, Landsat and Bhuvan/ISRO should each feed acquisition/ingestion independently; Bhuvan is not a downstream transformation of the others. Verify actual product access and supported operations per provider before committing integration scope.
4. **Add imagery serving between storage and the map.** Define an authenticated raster-tile/rendering path, preview generation, caching and bounds metadata. MapLibre's standard raster source consumes raster tiles/TileJSON; simply saving a COG does not implement the browser display path. See [MapLibre source specification](https://maplibre.org/maplibre-style-spec/sources/).
5. **Separate catalog registration from embedding indexing.** Register validated scenes and their footprints first. Generate versioned embeddings later and track their readiness separately. New scenes can be spatially searchable while embeddings are pending.
6. **Use sensor-aware processing dependencies.** Treat harmonization, masking/calibration, alignment and feature calculation as a processing graph chosen for the source product and task. The drawing's order should not become one universal sequence for SAR and optical data.
7. **Prepare candidate geometry and evidence before review.** Analysts need derived overlays, statistics and source references before making decisions. Final reports then incorporate those decisions.
8. **Make evaluation a delivery gate.** Define reference cases before model integration and measure spatial quality, task accuracy and retrieval quality as appropriate. Analyst feedback may affect ranking through explicit versioned rules; it should not silently retrain models.

## Implementation order

### 0. Agree integration contracts and the first acceptance dataset

Resolve which team owns acquisition, preprocessing, inference and retrieval. Inventory any external implementation before duplicating it. Define a versioned worker input/output interface and sample artifacts.

Set relationships for user -> project -> investigation -> analysis run -> jobs/results. An investigation is a persistent analyst question that can have multiple runs; a job is an execution record. Do not collapse these into one status field.

Define AOI coordinates/CRS, UTC dates, scene/assets, jobs, candidate geometry, predictions, review transitions, provenance and exports. Include nodata/quality masks, band names, units, processing/model versions, error shapes, pagination and score semantics. Generate matching frontend types from the agreed schema. Set embedding dimension/model contracts when selecting the embedding model.

Choose one small real AOI, two compatible optical acquisitions and one task, such as vegetation or water change. Establish reference outcomes and tolerances before implementation. STAC is a useful basis for scene/asset metadata: [STAC specification overview](https://stacspec.org/en/).

**Done when:** a sample request/result pair validates against executable contracts, and the platform and external pipeline teams agree on its meaning.

### 1. Make infrastructure and persisted domain data real

Create reproducible local services for PostgreSQL/PostGIS, Redis, object storage and the API. Add migrations and extension verification. Prepare pgvector support, while deferring its concrete embedding table/index until the model contract is known.

Implement users/authentication and project ownership, projects, investigations, AOIs, and bookmarks. Store actual timestamps and geometry. Add database/storage readiness checks separately from API liveness. Add domain tables incrementally as the next phases need them.

Replace mock investigations and browser-only bookmarks with typed API calls. Add access-isolation and persistence tests immediately.

**Done when:** an authenticated user can create/reopen a project, investigation and AOI after services restart, and another unauthorized user cannot read them.

### 2. Build the real map and AOI workflow

Replace MapSurface with MapLibre. Implement pan/zoom, coordinates and real scale, AOI drawing/edit/delete, GeoJSON import, server-side geometry validation and saved boundaries. Connect the existing investigation context to its real AOI. Choose a basemap suitable for the intended connected/offline deployment.

**Done when:** a saved AOI reloads at the correct geographic location and can be used as a validated analysis input.

### 3. Implement durable asynchronous jobs

Add Celery workers and Redis, a database-backed job state machine, progress/stages, structured failures, timeouts, bounded retries and cancellation semantics. Make work idempotent and arrange reliable dispatch/reconciliation so a broker outage does not strand committed jobs. Pass IDs and storage references through the queue rather than raster payloads.

Start with a small real storage/validation task to exercise the infrastructure. Then reuse it for ingestion and analysis. Separate CPU/GPU execution only as needed. Celery documents the importance of idempotent tasks and explicit retry behavior: [Celery tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html).

**Done when:** a job's progress survives API restarts and a retried task does not create duplicate records or artifacts.

### 4. Deliver ingestion, catalog search and imagery display

Begin with approved local GeoTIFF/COG inputs from the acceptance dataset. Validate format, georeferencing, CRS, extent, band/quality metadata, resolution and acquisition/source information. Persist raw assets with checksums and a stable source identity. Reject or quarantine incomplete inputs instead of guessing metadata.

Add indexed footprint/time/sensor search, previews and raster tiles; show real acquisitions in the map, layer panel and timeline. Add one optical provider adapter after the local ingestion path works. New arrivals should reuse the same ingestion jobs and idempotent registration, without rebuilding the catalog.

**Done when:** two real scenes can be ingested, found by AOI/date, displayed correctly and reingested without duplication.

### 5. Integrate one preprocessing and change-analysis pipeline

Integrate existing team code through the agreed adapter if available. Otherwise implement a narrow deterministic baseline first. For the chosen optical product, handle scale/nodata/quality masks, clipping, a common grid and appropriate resampling before calculating the selected feature/change measure. Validate sensor/product assumptions explicitly.

Produce real derived rasters, valid candidate polygons, defensible area statistics, evidence references and processing provenance. Keep threshold/change scores distinct from calibrated model probabilities. Exercise the full job path from Run analysis through completion.

**Done when:** the acceptance AOI produces repeatable real outputs within agreed spatial and task-quality tolerances, with masked pixels excluded and failures reported correctly.

### 6. Complete review, provenance and export

Implement ranked candidate lists, synchronized before/after evidence, change overlays, metadata and lineage. Add confirm/reject/needs-more-info decisions with reviewer, timestamp and revision/concurrency handling. Preserve an audit history.

Export GeoJSON, raster outputs where applicable, statistics and a provenance manifest; add a readable report. Generate these from persisted results and decisions, with authorized artifact access.

**Done when:** an analyst can create an AOI, select real imagery, run change analysis, review candidates and download a traceable result. This is the first operational MVP.

### 7. Expand the intelligence layer

Add evaluated classification/segmentation models. Introduce versioned scene/tile embeddings, pgvector search filtered by spatial/temporal/project scope, similar-site retrieval, clustering and explicit ranking rules.

If free-text semantic imagery search remains a requirement, select/evaluate a compatible text-image retrieval approach; a query box alone does not provide this capability. Distinguish text-to-image search, example-image similarity and structured location/date filters.

Connect analyst feedback to evaluated reranking, and make retraining a separate controlled workflow. Add discovery/retrieval/evaluation APIs and their UI screens.

**Done when:** classification, change detection and discovery each meet their own held-out evaluation criteria and expose model/embedding versions in provenance.

### 8. Expand providers, sensors and operational scale

Add remaining optical providers and Sentinel-1 SAR processing through independent adapters. Implement product-specific calibration, quality handling, speckle treatment and alignment. Evaluate cross-sensor comparisons before exposing them as interchangeable analysis inputs. Add Bhuvan/ISRO products after validating access and product suitability.

Extend incremental acquisition to incremental feature/embedding generation, with backfill/version migration when a model changes. Add worker resource limits, cache/storage policies, monitoring, backup/restore exercises, deployment automation and realistic load tests. Keep CI and focused integration tests running throughout all earlier phases.

**Done when:** new imagery flows through catalog and derived indexes without routine full rebuilds, and agreed availability, accuracy and processing-time targets are demonstrated.

## Immediate next implementation milestone

Build **persisted investigations and a real AOI map**, supported by agreed contracts and infrastructure:

1. Validate the backend Python environment and get the eight existing tests running.
2. Agree the investigation/analysis/job distinction and validate first integration samples.
3. Provision PostgreSQL/PostGIS and add initial migrations.
4. Implement minimal authentication/ownership plus project, investigation and AOI CRUD.
5. Replace the mock investigation list and localStorage bookmark store with APIs.
6. Add MapLibre and persist drawn/imported AOIs.
7. Test restart persistence, geometry validation and access isolation.

Continue immediately into jobs and local imagery ingestion after this milestone. Keep the existing shell/design system; the largest remaining work is data flow, processing and domain behavior.
