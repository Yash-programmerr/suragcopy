# Paired GeoTIFF change baseline

This is a separate, supervised geospatial baseline for the archived 2022/2023 imagery. It does **not** convert unlabelled imagery into training truth. The current 600 pairs have no verified binary building-change masks, so the real model is **untrained** and no real candidate polygons have been exported. Synthetic tests exercise the code only.

## Data and configuration

Source: `../../../../../pairs/paired_tiles/<tile>/2022.tif` and `2023.tif` relative to this module. These are 256 × 256 six-band uint16 GeoTIFFs on an EPSG:32643, 10 m export grid. The source TIFFs are never edited. The large original 2022/2023 TIFFs both describe their bands as B2/B3/B4/B8/B11/B12; the derived tile TIFFs have empty band descriptions. B11/B12 originated at 20 m and gain no new detail from the 10 m export grid. RGB preview uses B4/B3/B2. Both dates use one fixed `[0,3000] → [0,1]` engineering scale, configured in `config.example.json`. Different providers require their own band/radiometry configuration and verified usage rights.

`inventory.json` and `inventory.csv` contain original paths, SHA256s, per-date CRS, transforms, bounds, band count, dtype, nodata and source tags. `manifest.csv` contains derived paths, tile footprint, validity, provenance, scaling, registration metrics, split and blank `mask_path` with `label_verified=false`. `annotation_queue.csv` lists imagery for independent human labelling. Derived files stay in ignored `.runtime-v1/storage/paired-change/`.

Grid equality checks CRS, dimensions and affine transform. Optional grid warping resamples the *after* image onto the before grid into a new TIFF; continuous bands use bilinear and masks use nearest neighbour. It is disabled by default. Phase-correlation QC is diagnostic only: its estimated shift is never automatically applied. Thresholds 0.5/1.0 pixels are project engineering limits. Review flagged pairs manually, especially where seasonal change weakens correlation. High-resolution off-nadir imagery may require local registration (for example AROSICS).

This archive is already tiled into 256-pixel TIFFs, so the config uses tile size/stride 256/256. Setting 512 or 1024 against these files yields zero tiles; re-tile from the original large GeoTIFFs to obtain larger real windows. `pair.npz` carries the authoritative six-channel float32 before/after tensors and joint valid mask; PNGs are previews. Valid fraction minimum is 0.80. Overlap at inference is supported through tile/stride parameters.

To tile the larger source rasters, copy the example config to a local ignored runtime file and set `source_dir` to `../pairs/input`, `before_name` to `S2_2022_multiband_10m.tif`, `after_name` to `S2_2023_multiband_10m.tif`, `tile_size` to 512 or 1024, and a **new** `output_dir`. Pass `--config <file>` before the CLI subcommand. Never point the new output at the prepared 256-pixel dataset.

## Windows PowerShell commands

From repository root:

```powershell
py -3.11 -m venv .\backend\.venv-ml
& .\backend\.venv-ml\Scripts\Activate.ps1
python -m pip install -r .\backend\app\services\paired_change\requirements.txt
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
Push-Location .\backend
python -m app.services.paired_change.cli inventory
python -m app.services.paired_change.cli prepare
python -m pytest tests\test_paired_change.py -q
python -m app.services.paired_change.cli train --epochs 50 --batch-size 2
python -m app.services.paired_change.cli infer --checkpoint ..\.runtime-v1\storage\paired-change\checkpoints\best.pt
python -m app.services.paired_change.cli postprocess --minimum-area-m2 900
Pop-Location
& .\scripts\start-v1-native.ps1
& .\scripts\stop-v1-native.ps1
```

Current `train` command intentionally fails because no real `mask_path` exists. After independently annotating a subset, put 0/1 binary ground-truth TIFFs on matching CRS/grid (or 0/1 PNGs) in ignored runtime storage, set their `mask_path` in the manifest and set `label_verified=true` **only after independent review**. Training uses only verified, registration-passing labelled tiles. All windows from the same original AOI stay together. At least three genuinely independent AOIs are needed for train/validation/test; this current 600-tile export is **one AOI**, so adding masks alone will not permit a leakage-free held-out test. Obtain separate AOIs or design/document a buffered spatial partition before training. Do not randomly split neighbouring tiles.

Siamese U-Net shares its encoder, differences features at four scales, then decodes one change logit. AdamW defaults to LR 0.001, weight decay 0.0001; batch 2; 50 epochs; seed 42; shared flips/90-degree rotations; gradient clipping; CUDA mixed precision when available; 0.5 BCE-with-logits + 0.5 soft Dice. The threshold sweep 0.20–0.80 in 0.05 increments uses validation F1 and stores its selected threshold in `best.pt`, `last.pt`, and `best_metrics.json`. It then evaluates the held-out test once at that fixed threshold and writes `test_metrics.json`. An optional ChangeFormer adapter can consume the same manifest later; the Siamese U-Net is the working baseline.

Inference requires a real compatible checkpoint and writes georeferenced `change_probability.tif`, `change_mask.tif`, and PNG previews per tile. Postprocessing optionally opens/closes, polygonises, repairs geometry, filters minimum metric area, ranks by mean **model score** then area, and exports EPSG:4326 `outputs/candidates.geojson` and `outputs/candidates.csv`. Scores are not calibrated probabilities. V1 exposes dataset status at `GET /api/v1/investigations/{id}/paired-change`; authenticated `POST /api/v1/investigations/{id}/paired-change/infer` queues guarded inference/postprocessing on the existing Celery ML worker, using the separate Windows ML venv. Candidate GeoJSON/CSV routes are available only after an export exists. The worker keeps a heartbeat during long inference and will not overwrite an existing output. This pipeline does not mark candidates verified without human review.

## WSL services

```powershell
wsl -d Ubuntu-24.04 -u root -- systemctl status postgresql redis-server
wsl -d Ubuntu-24.04 -u root -- systemctl start postgresql redis-server
wsl -d Ubuntu-24.04 -u root -- systemctl stop redis-server postgresql
wsl -d Ubuntu-24.04 -u root -- pg_isready -h 127.0.0.1 -p 5433
wsl -d Ubuntu-24.04 -u root -- redis-cli -p 6380 ping
wsl -d Ubuntu-24.04 -u postgres -- psql -d surag_dev -c "SELECT extname,extversion FROM pg_extension WHERE extname IN ('postgis','vector');"
```

The native start/stop scripts manage these services. Stopping them does not delete data. Never commit private imagery, ADC files, credentials, checkpoints, tensors or derived rasters. Confirm provider-specific training and redistribution rights before using commercial imagery. Consumer map viewing rights alone do not establish those permissions.
