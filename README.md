# SURAG — Sentinel-2 intelligence platform

## Run archived Version 1.0 on this Windows machine

The active V1 setup runs without Docker. From this directory in PowerShell:

```powershell
& .\scripts\start-v1-native.ps1
```

Open `http://localhost:3001`. Stop it with `& .\scripts\stop-v1-native.ps1`. PostgreSQL/PostGIS/pgvector and Redis run in the dedicated Ubuntu WSL distribution; the API, workers, scheduler, and frontend run as Windows processes. See [README.native-v1.md](README.native-v1.md) for ports, data locations, and logs.

This repository implements a local, offline-first Sentinel-2 workflow in progress. The [delivery status](docs/sentinel2-delivery-status.md) tracks what is verified and what remains. The architecture target is a Next.js/Leaflet analyst UI, FastAPI, PostgreSQL with PostGIS and pgvector, Redis/Celery workers, local Sentinel-2 assets, semantic retrieval, change analysis, review, and export.

## Working now

- Local account/session login, projects, AOIs, investigations, scene catalog, analysis jobs, candidate review history, provenance endpoint, GeoJSON and change-mask export.
- Sentinel-2 L2A seven-band staged ingestion (`B02`, `B03`, `B04`, `B08`, `B11`, `B12`, `SCL`), checksums, AOI/date scene selection, and automatic incremental embedding in the packaged worker.
- Optical alignment to a shared 10 m grid, SCL quality masking, spectral features, and an **experimental** change candidate baseline.
- React Leaflet satellite map starting over India, with Esri World Imagery, authenticated before/after scene tiles, AOI drawing and persistence, distance measurement, live coordinates/scale, layer visibility/opacity, and linked candidate/similar-site selection.
- Immutable GeoJSON reference-set import, geographic split checks, four-class site evaluation, a compact local Siamese U-Net and region-classifier training/inference path, frozen per-class policy calibration, versioned feedback reranking, revision-safe review, and checksummed COG/GeoJSON/PDF/provenance bundles. These are **experimental until the release gate passes**.
- Native Windows frontend, API, Celery workers, and scheduler with PostgreSQL/PostGIS/pgvector and Redis in WSL.

Natural-language search uses locally indexed RemoteCLIP tile embeddings with AOI/date filters. Its similarity and spectral change scores are uncalibrated indices. Candidate records retain per-scene spectral evidence and the earliest supported **observation** among available intermediate images; this is not the event date. No independently reviewed Maharashtra labels or trained change weights are present yet, so the four-class precision gate is not met.

The first account can be created through the Login screen when the database has no users. Existing deployments use their existing account. V1 runtime data and model assets belong in `.runtime-v1/storage/`. Runtime analysis uses local assets. The default satellite basemap requires an internet connection; set up an authorised local XYZ tile server and the frontend tile URL before disconnecting if offline map imagery is required.

To stage a public Sentinel-2 L2A scene during **online preparation** (not runtime):

```powershell
cd backend
& .\.venv-dev\Scripts\python.exe -m scripts.stage_sentinel2 --year 2024 --bbox 73.105 19.05 73.14 19.09
```

The resulting manifest appears in the Projects screen for ingestion. Staging uses Earth Search and must finish before offline evaluation. This pilot is limited to a Maharashtra extent in EPSG:32643 and AOIs up to 100 km².

The map now uses Esri World Imagery as its satellite basemap, with the provider credit visible on the map. It is an online service subject to [Esri service terms](https://www.esri.com/en-us/legal/terms/web-site-service); do not harvest its tiles for offline use. `NEXT_PUBLIC_SATELLITE_TILE_URL` and `NEXT_PUBLIC_SATELLITE_ATTRIBUTION` can select an authorised local XYZ source and its attribution at build time. The existing `frontend/public/basemap/` extracts remain stored for data provenance but are not rendered or requested by the map. Ingested Sentinel-2 scene tiles continue to come from the authenticated local API.

## Verification

```powershell
cd backend
$env:RUN_DB_TESTS='1'
& .\.venv-dev\Scripts\python.exe -m pytest -q
$env:RUN_REAL_SCENE_TESTS='1'
& .\.venv-dev\Scripts\python.exe -m pytest tests/test_staged_scene_integration.py -q
& .\.venv-dev\Scripts\python.exe -m scripts.smoke_packaged
```

The last command exercises the packaged API, both workers, Redis, and database on three genuine staged dates, then removes its test records. From `frontend`, `npm run build` checks the production UI.

Original plans and design notes remain in `docs/`; use the [delivery status](docs/sentinel2-delivery-status.md) for the current implementation order.

For four-class scientific evaluation, follow the [reference-labeling protocol](docs/reference-labeling-protocol.md). Import independently reviewed EPSG:4326 GeoJSON reference sets through `POST /api/v1/projects/{project_id}/reference-sets`, train from `train` sets, calibrate only on `calibration`, and submit a completed run with its exact policy to `POST /api/v1/evaluations` for the untouched holdout. The older exploratory evaluator remains available:

```powershell
cd backend
& .\.venv-dev\Scripts\python.exe -m scripts.evaluate_candidates --run-id ANALYSIS_ID --labels PATH_TO_LABELS.geojson --output evaluation.json
```

Its proposed threshold is **in-sample** and cannot satisfy the release gate. All four holdout classes need ≥90% observed site precision and ≥50 predicted sites each.

### Map verification

From `frontend`, run `npm run test:map` for deterministic browser coverage of drawing/retry, scene switching, layer controls, measurement, result selection, mobile resizing and navigation. The Windows configuration uses installed Microsoft Edge. On another platform, set `PLAYWRIGHT_CHANNEL=chromium` and install the Playwright Chromium browser first.

To include the real API/database/imagery smoke test, start the native V1 stack with staged scenes, then set `RUN_LIVE_MAP_TESTS=1` and `SURAG_UI_URL=http://localhost:3001` before running the tests. The test creates a temporary account and project, checks real Esri satellite tiles, authenticated scene tiles and drawn AOI persistence after reload, and deletes its own records in cleanup. It does not modify existing accounts or scene assets.
