# City Sentinel-2 datasets

SURAG Projects → **Import city dataset** searches Indian city boundaries, plans a dated `COPERNICUS/S2_SR_HARMONIZED` inventory, downloads usable city windows directly from Google Earth Engine, and saves an offline dataset. The inventory records every intersecting granule, including rejected or cloudy acquisitions. Choose the seven-band city COG format for new imports or the legacy band-wise format for existing workflows. Both use a frozen city UTM grid and feed the same chronology, annotation, prediction and export paths. Imported imagery alone is **not** ground truth.

The **Seven-band city COG** option creates a separate immutable dataset. It groups granules by datatake, checks whole-AOI valid and clear coverage, then downloads grid-aligned windows. One citywide Float32 COG per accepted acquisition stores `B02, B03, B04, B08, B11, B12, SCL` in that order. Reflectance is scaled once to physical units; SCL remains categorical with a recorded native 20 m resolution. A JSON sidecar and frozen manifest retain source metadata, quality, grid, visualization and checksums. The pre-download plan includes a conservative peak disk estimate and enforces the configured reserve. Existing band-wise datasets stay readable.

Use **Index dataset for semantic search** after imagery is ready. Search in Analyze can then target the exact dataset across its dates. Tiles are stable 256 × 256 grid windows with 224-pixel stride; pixels stay in the parent COG until a selected tile is exported as a ZIP containing `tile.tif` and `metadata.json`. Search readiness and imagery readiness are separate from reviewed-label training readiness.

## Start services

The standard stack needs PostgreSQL/PostGIS, Redis, API, CPU and ML workers, scheduler, and frontend:

```powershell
docker compose build api frontend
docker compose --profile ml build ml-worker
docker compose up -d db redis
docker compose run --rm migrate
docker compose --profile ml up -d --no-build api worker ml-worker scheduler frontend
```

For direct GEE acquisition, this machine's local `.env` sets `GEE_PROJECT=fiery-glass-507917-j0` and points `GOOGLE_ADC_PATH` to an existing credential file outside the repository. The path uses forward slashes because Docker Compose interprets backslash escapes in quoted `.env` values. Authentication, inventory, a tiny quality check and direct download have been verified. If credentials need to be renewed, install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and run the following in your own PowerShell session. The first command opens a Google browser sign-in; do not copy the generated JSON into the repository or share its contents.

```powershell
gcloud auth application-default login
gcloud auth application-default set-quota-project fiery-glass-507917-j0
$adcFile = Join-Path $env:APPDATA 'gcloud\application_default_credentials.json'
Test-Path -LiteralPath $adcFile  # must print True
```

Set `GOOGLE_ADC_PATH=<absolute path to your actual ADC file, with forward slashes>` in the local `.env`, and set `GEOCODER_USER_AGENT` to an identifying application string with a maintainer contact. The acquisition container mounts that host file read-only. Then:

```powershell
docker compose --profile acquisition build acquisition
docker compose --profile acquisition up -d --no-build acquisition
```

The acquisition worker alone receives the Google credential mount. The API and local analysis workers do not need it. Public Nominatim is used only on submitted searches, shared at no more than one request per second and cached. The UI shows plan/import failure if Earth Engine project, quota, credentials, or online worker are unavailable. No alternate provider is selected on failure. Optional dedicated training worker: `docker compose --profile training up -d training-worker`; run only one worker consuming the `training` queue. The GPU profile needs a working NVIDIA Container Toolkit: `docker compose --profile gpu-training build gpu-training-worker` and `docker compose --profile gpu-training up -d gpu-training-worker`.

## Analyst workflow

1. Open Projects, choose a project, submit a city search, inspect the boundary source and date interval, and request a plan. Inspect inventory and storage estimate before starting import. Bounding boxes are identified as such and can be replaced by an edited AOI.
2. Start import. Acquisition freezes the collection, city geometry and grid, saves all inventory metadata, runs SCL/validity quality checks, downloads accepted windows, and registers local COGs. Pause, resume, retry and cancellation preserve verified chunks. Dates with no usable window remain visible in inventory; they do not become synthetic observations.
3. In the dataset workspace, inspect chronological observations and suggested date pairs. A pair has a stable 256-pixel ground patch. Draw reviewed coverage and sites labeled construction, clearance, water variation, road development, or unknown. Save and submit the draft. A different authorized account reviews it; after approval, the project owner locks an immutable reference set. Unreviewed pixels are excluded from learning.
4. Select frozen dataset versions and reviewed **train** references to start local training. A separate training geography becomes the internal validation subset. Training registers experimental detector/classifier weights and a provisional policy. Independently reviewed **calibration** references freeze a decision policy. A one-time untouched **holdout** request reports observed precision, recall, Wilson interval, support and false alarms/km². The scientific gate requires each class to reach ≥90% observed site precision with ≥50 predicted sites. Failure leaves the model experimental.
5. Choose dates and a model policy for a city prediction or open a selected patch in Analyze. City batches use 896-pixel core blocks and context halos; their merged COG and GeoJSON include checksums and lineage. Block analyses retain existing candidate review, evidence and result export. Generate an offline dataset bundle on demand; its ZIP contains imagery and reviewed labels, while the ZIP checksum is stored beside the file.

## Verification and present limits

The backend provider-independent integration tests simulate a cloudy granule with a clear city, direct downloads, duplicate-delivery recovery, COG derivatives, date pairs, independent review, locked references, bundle integrity, one-epoch CPU training and city-block prediction against real PostGIS. All available backend checks pass with `cd backend; $env:RUN_DB_TESTS='1'; $env:RUN_ML_TESTS='1'; .venv-ml/Scripts/python.exe -m pytest -q` (40 passed, one optional test skipped). Frontend production validation passes with `cd frontend; npm run build`; the full browser suite passes 13 cases with one live-login case skipped. The rebuilt API and acquisition worker are running locally; the API health route responds OK.

A real Bhopal **small AOI** (64 × 68 pixels; 2024-01-01) completed GEE inventory, quality check, direct download, seven checked COGs, thumbnail and immutable dataset manifest. This establishes the acquisition path, not temporal training readiness. A separate five-year inventory of the Bhopal **city-result bounding box** (not a municipal boundary) found 782 granules in 406 observations and estimated **349.8 GiB uncompressed** before bundle duplication; it remains planned because that exceeds available E: space and its AOI is too broad. The analyst will draw a smaller Bhopal AOI in Projects before starting the production import. Earth Engine reports this project has exceeded its noncommercial monthly compute quota and is in [restricted mode](https://developers.google.com/earth-engine/guides/noncommercial_tiers#restricted_mode); requests still succeeded, but throughput can be reduced. A real multi-date dataset, independently reviewed labels, trained weights and held-out accuracy remain pending. Test fixtures and the one-date live import do not establish scientific accuracy.

Storage stays under `storage/` on E:. Keep at least `max(20 GiB, 10% of volume capacity)` free. Import pauses before consuming the reserve and keeps completed artifacts. Only `COPERNICUS/S2_SR_HARMONIZED` surface reflectance is accepted; L1C substitution is disabled. Reflectance is stored in physical units, with original native band resolutions retained in asset metadata. SWIR resampled to 10 m does not gain 10 m source detail. The observation quality and model input contract are versioned in dataset manifests.

### Bhopal three-year bounding-box run (30 September 2026)

Dataset `faa0acc3-ce5c-4fdf-9e43-b64b206b85b2` uses the saved city-search bounding box (about 1,161 km²), 29 September 2023 through 29 September 2026 inclusive. Its inventory contains 487 granules in 242 datatakes. The seven-band COG peak estimate is 76.4 GiB, including assembly and chunks, below the available E: space after the configured reserve. The older four-year import remains paused. Three pilot dates (2023-11-02, 2024-11-11, 2025-11-11) passed real band/grid/SCL/scale, checksum and tile round-trip checks; 245 ground windows generated 735 tile-date records and 118 suggested date pairs. A real RemoteCLIP text query returned project- and dataset-scoped Bhopal hits. The full interval import was then dispatched as resumable job `5a9f6f21-0634-43a6-a2ea-b9977982ca7c`; check its current state in the dataset workspace. Its eventual accepted-scene count depends on whole-AOI coverage and clear-pixel quality, and training still requires independent human review.
