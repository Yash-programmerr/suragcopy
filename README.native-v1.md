# Version 1.0 without Docker

Run every PowerShell command below from the **V1 repository root**:

```powershell
Set-Location 'E:\surag vishwas integration version 1.0\Surah Vishwas intgration\surag'
```

This native stack has Windows frontend, FastAPI backend, Celery CPU worker, Celery ML worker and Celery Beat scheduler. The dedicated `Ubuntu-24.04` WSL distribution has PostgreSQL 16/PostGIS/pgvector and Redis 7. Docker is not required. Ports are frontend **3001**, API **8001**, PostgreSQL **5433**, Redis **6380**. The frontend uses `/local-api` to reach this V1 API.

## Daily use: start everything

Open **one PowerShell window** in the repository root and run:

```powershell
& .\scripts\start-v1-native.ps1
```

The script starts/keeps WSL alive, starts PostgreSQL and Redis, checks both connections, then starts the API, CPU and ML workers, scheduler and frontend. It records only its own process IDs in `.runtime-v1/processes.json`. Leave the services running while using the app; the PowerShell window may close after the ready message. Open `http://localhost:3001`; the backend health URL is `http://localhost:8001/api/v1/health`.

Check the full path from the browser through the V1 backend:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8001/api/v1/health'
Invoke-RestMethod 'http://127.0.0.1:3001/local-api/api/v1/health'
wsl -d Ubuntu-24.04 -u root -- pg_isready -h 127.0.0.1 -p 5433
wsl -d Ubuntu-24.04 -u root -- redis-cli -p 6380 ping
```

Both health responses should show version `1.0`, PostgreSQL should accept connections, and Redis should return `PONG`.

To stop **only the managed V1 native stack** and keep its data:

```powershell
& .\scripts\stop-v1-native.ps1
```

This stops the V1 Windows processes and the dedicated WSL services. It does not delete PostgreSQL, Redis, imagery, models, checkpoints or the latest Docker stack. To restart, run `start-v1-native.ps1` again.

## One-time setup or repairing a missing dependency

On this machine the environments and migrated V1 database already exist. Do not recreate them for daily startup. Check prerequisites first:

```powershell
py -3.11 --version
node.exe --version
npm.cmd --version
wsl --list --verbose
```

Keep the existing `.env.v1.native` file and its database password. Only if it is missing, create it from the example and fill the V1 database credentials locally. Never commit or print the filled file:

```powershell
if (-not (Test-Path .\.env.v1.native)) {
    Copy-Item .\.env.v1.native.example .\.env.v1.native
    notepad.exe .\.env.v1.native
}
```

The environment loader below sets variables only in the **current PowerShell process**. Use it before manual service commands, migrations or the frontend build. The managed start script loads the same file itself:

```powershell
. .\scripts\load-v1-native-env.ps1
```

If the backend virtual environment is missing, create it and install the archived API requirements. RemoteCLIP indexing also needs its existing pinned CPU PyTorch/OpenCLIP packages:

```powershell
if (-not (Test-Path .\backend\.venv-v1\Scripts\python.exe)) { py -3.11 -m venv .\backend\.venv-v1 }
& .\backend\.venv-v1\Scripts\python.exe -m pip install -r .\backend\requirements.txt
& .\backend\.venv-v1\Scripts\python.exe -m pip install 'torch==2.5.1+cpu' 'torchvision==0.20.1+cpu' --index-url https://download.pytorch.org/whl/cpu
& .\backend\.venv-v1\Scripts\python.exe -m pip install 'open_clip_torch==3.2.0' 'timm==1.0.30'
```

If frontend packages or build output are missing, install from `package-lock.json` and build with the **V1 env loaded** so the API rewrite uses port 8001:

```powershell
. .\scripts\load-v1-native-env.ps1
Push-Location .\frontend
npm.cmd ci
npm.cmd run build
Pop-Location
```

The existing WSL distro has the migrated `surag_dev` database. For a fresh WSL distro, `scripts/setup-v1-wsl.sh` installs/configures PostgreSQL and Redis, but the V1 database still needs a separate restore from the preserved `.v1-migration/` backup. Do not run the restore against an existing database.

On a **fresh, empty** `Ubuntu-24.04` distro only, the package setup command is:

```powershell
$linuxSetup = (wsl -d Ubuntu-24.04 -- wslpath -a (Resolve-Path .\scripts\setup-v1-wsl.sh).Path).Trim()
wsl -d Ubuntu-24.04 -u root -- bash $linuxSetup
```

For the already configured distro on this machine, start services and run pending schema migrations as follows:

```powershell
wsl -d Ubuntu-24.04 -u root -- systemctl start postgresql redis-server
. .\scripts\load-v1-native-env.ps1
Push-Location .\backend
& .\.venv-v1\Scripts\python.exe -m alembic -c alembic.ini upgrade head
Pop-Location
```

The high-resolution before/after JPG/PNG model has an isolated environment. Set it up only if its source, environment or checkpoint is missing:

```powershell
& .\scripts\setup-v1-highres.ps1
```

The supervised GeoTIFF baseline has a **separate** Windows ML environment. If it is missing:

```powershell
if (-not (Test-Path .\backend\.venv-ml\Scripts\python.exe)) { py -3.11 -m venv .\backend\.venv-ml }
& .\backend\.venv-ml\Scripts\python.exe -m pip install -r .\backend\app\services\paired_change\requirements.txt
& .\backend\.venv-ml\Scripts\python.exe -c 'import torch; print(torch.__version__, torch.cuda.is_available())'
```

## Start each component manually (debugging)

Use this section **instead of** `start-v1-native.ps1`; do not launch duplicate processes on the same ports. Keep a separate PowerShell window open for each foreground Windows process. First start the dedicated WSL services:

```powershell
wsl -d Ubuntu-24.04 -u root -- systemctl start postgresql redis-server
wsl -d Ubuntu-24.04 -u root -- pg_isready -h 127.0.0.1 -p 5433
wsl -d Ubuntu-24.04 -u root -- redis-cli -p 6380 ping
```

If WSL shuts down between commands on this host, keep one separate WSL terminal open with `wsl -d Ubuntu-24.04 -u root -- sleep infinity` while the manually started Windows processes run.

**Terminal 1 — FastAPI backend (port 8001):**

```powershell
. .\scripts\load-v1-native-env.ps1
Push-Location .\backend
& .\.venv-v1\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

**Terminal 2 — Celery CPU worker:**

```powershell
. .\scripts\load-v1-native-env.ps1
Push-Location .\backend
& .\.venv-v1\Scripts\python.exe -m celery -A app.workers.celery_app:celery_app worker --loglevel=info --pool=solo --queues=cpu --hostname='v1-cpu@%h'
```

**Terminal 3 — Celery ML worker:**

```powershell
. .\scripts\load-v1-native-env.ps1
Push-Location .\backend
& .\.venv-v1\Scripts\python.exe -m celery -A app.workers.celery_app:celery_app worker --loglevel=info --pool=solo --queues=ml --hostname='v1-ml@%h'
```

**Terminal 4 — Celery Beat scheduler:**

```powershell
. .\scripts\load-v1-native-env.ps1
Push-Location .\backend
& .\.venv-v1\Scripts\python.exe -m celery -A app.workers.celery_app:celery_app beat --loglevel=info --schedule=..\.runtime-v1\celerybeat-schedule
```

**Terminal 5 — Next.js frontend (port 3001):**

```powershell
. .\scripts\load-v1-native-env.ps1
Push-Location .\frontend
node.exe .\node_modules\next\dist\bin\next start -p 3001 -H 127.0.0.1
```

For manual mode, stop each foreground Windows process with **Ctrl+C** in its own terminal, then stop the dedicated WSL services if V1 no longer needs them:

```powershell
wsl -d Ubuntu-24.04 -u root -- systemctl stop redis-server postgresql
```

Do not use `stop-v1-native.ps1` as the only cleanup for processes started manually; that script tracks only processes launched by `start-v1-native.ps1`.

## Status and logs

```powershell
Invoke-RestMethod 'http://127.0.0.1:8001/api/v1/health'
Invoke-RestMethod 'http://127.0.0.1:3001/local-api/api/v1/health'
Get-Content .\.runtime-v1\api.err.log -Tail 50
Get-Content .\.runtime-v1\worker.out.log -Tail 50
Get-Content .\.runtime-v1\ml-worker.out.log -Tail 50
Get-Content .\.runtime-v1\scheduler.out.log -Tail 50
Get-Content .\.runtime-v1\frontend.err.log -Tail 50
wsl -d Ubuntu-24.04 -u postgres -- psql -d surag_dev -c "SELECT extname,extversion FROM pg_extension WHERE extname IN ('postgis','vector');"
```

Logs are present for managed startup. Process IDs and logs are in `.runtime-v1/`; runtime data is in `.runtime-v1/storage/`. `.env.v1.native` is Git-ignored. The preserved migrated Docker database and Redis snapshots are in Git-ignored `.v1-migration/` for recovery.

The V1 runtime storage migrated from Docker was empty. Archived Sentinel-2 scenes and RemoteCLIP weights were subsequently copied into `.runtime-v1/storage/`; the ten scenes are registered and the four scenes covering the saved Mumbai area are indexed.

## New structure detection from paired high-resolution images

For an investigation, create a named directory under `.runtime-v1/storage/highres/<investigation-id>/`. Place one `before.png` or `before.jpg` and one `after.png` or `after.jpg` in it. Both must show the same place at the same scale. For the current Mumbai investigation, an example is:

`E:\surag vishwas integration version 1.0\Surah Vishwas intgration\surag\.runtime-v1\storage\highres\2fea049d-0172-430b-a542-af0cbaeb738e\site-2024-2026\before.png`

Put `after.png` beside it. JPEG names are accepted too. The Analyze page displays the actual input directory. Register the pair name there, run detection, inspect the before/after/overlay images, then confirm or reject each suggestion. Only confirmed suggestions count as verified structures. JPG/PNG results are image-space boxes, not geographic coordinates. A pair with insufficient visual alignment is rejected.

The isolated MBCTD runtime is installed by `& .\scripts\setup-v1-highres.ps1`. Its source and weights are stored under ignored `.runtime-v1/`; the V1 API environment is unchanged. The model repository describes its license as CC BY-NC 4.0, so this integration is for research/personal use. The pretrained model may make mistakes on user imagery; analyst confirmation is required before a result appears as verified. Current RemoteCLIP tile similarity is not used to label new structures.

## Archived 2022/2023 Sentinel-2 pairs

The 600 matching RGB PNG tiles from `../pairs/model_dataset/2022` and `2023` are copied and checksum-verified in `.runtime-v1/storage/sentinel2-pairs/2022-2023/<tile-name>/before.png` and `after.png`. `manifest.json` records each pair's checksums, CRS, bounds, and 10 m pixel resolution. Re-run the idempotent import with:

```powershell
& .\backend\.venv-v1\Scripts\python.exe .\scripts\import-v1-sentinel-pairs.py
```

These are 256 × 256 Sentinel-2 reference tiles, not high-resolution building imagery. They remain separate from `storage/highres/` and are not registered for MBCTD detection, which would risk false construction candidates at 10 m/pixel. The original PNGs and georeferenced TIFFs in `../pairs/` remain untouched. Use genuinely high-resolution same-view images for the construction workflow above.

The separate supervised GeoTIFF baseline is documented in `backend/app/services/paired_change/README.md`. It inventories all 600 original GeoTIFF pairs and prepares multispectral tensors, RGB previews, an annotation queue, and a V1 read-only API status. No verified binary change masks exist yet, so real model training and building candidate export remain blocked.

To rerun the currently available inventory and preprocessing, or its tests:

```powershell
Push-Location .\backend
& .\.venv-ml\Scripts\python.exe -m app.services.paired_change.cli inventory
& .\.venv-ml\Scripts\python.exe -m app.services.paired_change.cli prepare
& .\.venv-ml\Scripts\python.exe -m pytest tests\test_paired_change.py -q
Pop-Location
```

The outputs are `.runtime-v1/storage/paired-change/inventory.csv`, `manifest.csv`, `annotation_queue.csv` and per-tile `pair.npz`/RGB previews. Current counts: 600 valid pairs, 600 prepared tiles, 576 registration-QC pass, 24 review flags and zero verified ground-truth masks. **Do not run training/inference expecting real results yet.** After independently reviewed 0/1 masks and independent train/validation/test AOIs are available, set `mask_path` and `label_verified=true` for those manifest rows and use:

```powershell
Push-Location .\backend
& .\.venv-ml\Scripts\python.exe -m app.services.paired_change.cli train --epochs 50 --batch-size 2
& .\.venv-ml\Scripts\python.exe -m app.services.paired_change.cli infer --checkpoint ..\.runtime-v1\storage\paired-change\checkpoints\best.pt
& .\.venv-ml\Scripts\python.exe -m app.services.paired_change.cli postprocess --minimum-area-m2 900
Pop-Location
```

The native API exposes authenticated dataset status at `GET /api/v1/investigations/<id>/paired-change`. After a compatible checkpoint exists, `POST /api/v1/investigations/<id>/paired-change/infer` queues inference and postprocessing on the existing Celery ML worker. The exported GeoJSON/CSV routes are linked in the status response. It currently reports `awaiting_verified_binary_masks` and blocks inference; this is expected.
