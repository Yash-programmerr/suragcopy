"""Pair discovery, geospatial QC, and model-ready derivation without source edits."""

from __future__ import annotations

import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.warp import reproject
from rasterio.windows import Window
from rasterio.vrt import WarpedVRT


def load_config(path: str | Path) -> dict:
    file = Path(path).resolve()
    config = json.loads(file.read_text(encoding="utf-8"))
    base = Path(__file__).resolve().parents[4]
    for key in ("source_dir", "output_dir"):
        config[key] = str((base / config[key]).resolve()) if not Path(config[key]).is_absolute() else config[key]
    if config["tile_size"] not in (256, 512, 1024) or not 1 <= config["stride"] <= config["tile_size"]:
        raise ValueError("tile_size must be 256/512/1024 and stride must be within tile_size")
    if not 0 < config["minimum_joint_valid_fraction"] <= 1:
        raise ValueError("minimum_joint_valid_fraction must be in (0, 1]")
    if len(config["band_names"]) < 1 or config["reflectance_max"] <= config["reflectance_min"]:
        raise ValueError("Invalid band/scaling configuration")
    return config


def file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover(source: Path, before_name: str, after_name: str) -> list[tuple[str, Path | None, Path | None]]:
    if not source.is_dir():
        raise FileNotFoundError(source)
    if (source / before_name).is_file() or (source / after_name).is_file():
        return [(source.name, source / before_name if (source / before_name).is_file() else None,
                 source / after_name if (source / after_name).is_file() else None)]
    return [(folder.name, folder / before_name if (folder / before_name).is_file() else None,
             folder / after_name if (folder / after_name).is_file() else None)
            for folder in sorted(source.iterdir()) if folder.is_dir()]


def grid_matches(before, after, tolerance: float = 1e-6) -> bool:
    return (before.crs == after.crs and before.width == after.width and before.height == after.height
            and np.allclose(tuple(before.transform), tuple(after.transform), atol=tolerance, rtol=0))


def phase_shift(before_rgb: np.ndarray, after_rgb: np.ndarray) -> tuple[float, float, float]:
    """Diagnostic translation only. Never use its shift to alter pixels automatically."""
    a, b = before_rgb.mean(axis=2), after_rgb.mean(axis=2)
    a = np.diff(a, axis=0, prepend=a[:1]) + np.diff(a, axis=1, prepend=a[:, :1])
    b = np.diff(b, axis=0, prepend=b[:1]) + np.diff(b, axis=1, prepend=b[:, :1])
    a, b = a - a.mean(), b - b.mean()
    spectrum = np.fft.fft2(a) * np.conj(np.fft.fft2(b))
    spectrum /= np.maximum(np.abs(spectrum), 1e-10)
    correlation = np.abs(np.fft.ifft2(spectrum))
    row, col = np.unravel_index(np.argmax(correlation), correlation.shape)
    row = float(row if row <= a.shape[0] // 2 else row - a.shape[0])
    col = float(col if col <= a.shape[1] // 2 else col - a.shape[1])
    peak = float(correlation.max() / max(float(np.linalg.norm(correlation)), 1e-10))
    return row, col, peak


def scaling(array: np.ndarray, config: dict) -> np.ndarray:
    low, high = config["reflectance_min"], config["reflectance_max"]
    return ((np.clip(array.astype(np.float32), low, high) - low) / (high - low)).astype(np.float32)


def _rgb(array: np.ndarray, config: dict) -> np.ndarray:
    channels = [array[index - 1] for index in config["rgb_bands_one_based"]]
    return (np.transpose(scaling(np.stack(channels), config), (1, 2, 0)) * 255).round().astype(np.uint8)


def _metadata(source) -> dict:
    return {"crs": str(source.crs), "transform": list(source.transform)[:6],
            "width": source.width, "height": source.height, "bounds": list(source.bounds),
            "pixel_size": list(source.res), "bands": source.count, "dtype": list(source.dtypes),
            "nodata": source.nodata, "band_descriptions": list(source.descriptions), "tags": source.tags()}


def _joint_valid_fraction(before, after) -> float:
    valid_pixels = 0
    total_pixels = before.width * before.height
    for _, window in before.block_windows(1):
        valid_pixels += int(((before.dataset_mask(window=window) > 0) & (after.dataset_mask(window=window) > 0)).sum())
    return valid_pixels / total_pixels


def inventory(config: dict) -> list[dict]:
    output = Path(config["output_dir"])
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for pair_id, before_path, after_path in discover(Path(config["source_dir"]), config["before_name"], config["after_name"]):
        row = {"source_pair_id": pair_id, "before_path": str(before_path or ""), "after_path": str(after_path or ""),
               "before_sha256": file_hash(before_path) if before_path else "", "after_sha256": file_hash(after_path) if after_path else ""}
        if not before_path or not after_path:
            row["status"] = "missing_before" if not before_path else "missing_after"
        else:
            try:
                with rasterio.open(before_path) as before, rasterio.open(after_path) as after:
                    row["before"] = _metadata(before)
                    row["after"] = _metadata(after)
                    row["joint_valid_fraction"] = _joint_valid_fraction(before, after) if grid_matches(before, after) else None
                    problems = []
                    if before.crs != after.crs: problems.append("crs_mismatch")
                    if (before.width, before.height) != (after.width, after.height): problems.append("dimension_mismatch")
                    if not np.allclose(tuple(before.transform), tuple(after.transform), atol=1e-6, rtol=0): problems.append("transform_mismatch")
                    if before.count != after.count or before.count != len(config["band_names"]): problems.append("band_count_mismatch")
                    if row["joint_valid_fraction"] is not None and row["joint_valid_fraction"] < config["minimum_joint_valid_fraction"]: problems.append("insufficient_valid_pixels")
                    row["status"] = ",".join(problems) or "valid"
            except Exception as exc:
                row["status"] = f"unreadable:{type(exc).__name__}"
        rows.append(row)
    (output / "inventory.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    with (output / "inventory.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["source_pair_id", "before_path", "after_path", "before_sha256", "after_sha256", "status", "joint_valid_fraction", "before_crs", "after_crs", "before_transform", "after_transform", "bands", "pixel_size", "nodata", "bounds"])
        writer.writeheader()
        for row in rows:
            a, b = row.get("before", {}), row.get("after", {})
            writer.writerow({key: row.get(key, "") for key in ("source_pair_id", "before_path", "after_path", "before_sha256", "after_sha256", "status", "joint_valid_fraction")}
                            | {"before_crs": a.get("crs"), "after_crs": b.get("crs"), "before_transform": a.get("transform"), "after_transform": b.get("transform"), "bands": a.get("bands"), "pixel_size": a.get("pixel_size"), "nodata": a.get("nodata"), "bounds": a.get("bounds")})
    return rows


def _aligned_after(before, after, config: dict, folder: Path) -> Path:
    if grid_matches(before, after):
        return Path(after.name)
    if not config["warp_after_if_grid_differs"]:
        raise ValueError("grid_mismatch: opt in to non-destructive after-image warp")
    if before.crs is None or after.crs is None:
        raise ValueError("Cannot warp imagery without CRS")
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / "aligned-after.tif"
    if destination.exists():
        raise FileExistsError(f"Derived product already exists: {destination}")
    profile = before.profile.copy()
    profile.update(count=after.count, dtype=after.dtypes[0], nodata=after.nodata, compress="deflate")
    with rasterio.open(destination, "w", **profile) as dst:
        for band in range(1, after.count + 1):
            reproject(source=rasterio.band(after, band), destination=rasterio.band(dst, band),
                      src_transform=after.transform, src_crs=after.crs, dst_transform=before.transform,
                      dst_crs=before.crs, resampling=Resampling[config["resampling"]])
        with WarpedVRT(after, crs=before.crs, transform=before.transform, width=before.width,
                       height=before.height, resampling=Resampling.nearest) as mask_vrt:
            for _, window in dst.block_windows(1):
                dst.write_mask(mask_vrt.dataset_mask(window=window), window=window)
    return destination


def _write_manifest(rows: list[dict], path: Path) -> None:
    keys = ["tile_id", "source_pair_id", "source_aoi_id", "before_year", "after_year", "row_offset", "column_offset", "tile_width", "tile_height", "crs", "transform", "bounds", "before_tensor_path", "after_tensor_path", "before_png", "after_png", "before_geotiff", "after_geotiff", "mask_path", "label_verified", "valid_fraction", "split", "registration_status", "shift_row_px", "shift_col_px", "shift_magnitude_px", "registration_metric", "band_names", "scaling", "source_provider", "source_product", "license_notes"]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def prepare(config: dict) -> list[dict]:
    output = Path(config["output_dir"])
    if not (output / "inventory.json").is_file():
        inventory(config)
    sources = json.loads((output / "inventory.json").read_text(encoding="utf-8"))
    prior = {}
    if (output / "manifest.csv").is_file():
        with (output / "manifest.csv").open(newline="", encoding="utf-8") as stream:
            prior = {row["tile_id"]: row for row in csv.DictReader(stream)}
    rows = []
    for source in sources:
        permitted_warp = config["warp_after_if_grid_differs"] and all(
            problem in {"crs_mismatch", "dimension_mismatch", "transform_mismatch"}
            for problem in source["status"].split(",")
        )
        if source["status"] != "valid" and not permitted_warp:
            continue
        before_path, after_path = Path(source["before_path"]), Path(source["after_path"])
        if file_hash(before_path) != source["before_sha256"] or file_hash(after_path) != source["after_sha256"]:
            raise ValueError(f"Source GeoTIFF changed since inventory: {source['source_pair_id']}")
        pair_folder = output / "tiles" / source["source_pair_id"]
        with rasterio.open(before_path) as before, rasterio.open(after_path) as after_original:
            if before.width < config["tile_size"] or before.height < config["tile_size"]:
                continue
            aligned_path = _aligned_after(before, after_original, config, pair_folder)
            with rasterio.open(aligned_path) as after:
                for row in range(0, before.height - config["tile_size"] + 1, config["stride"]):
                    for col in range(0, before.width - config["tile_size"] + 1, config["stride"]):
                        window = Window(col, row, config["tile_size"], config["tile_size"])
                        valid = (before.dataset_mask(window=window) > 0) & (after.dataset_mask(window=window) > 0)
                        fraction = float(valid.mean())
                        if fraction < config["minimum_joint_valid_fraction"]:
                            continue
                        left_raw, right_raw = before.read(window=window), after.read(window=window)
                        left_rgb, right_rgb = _rgb(left_raw, config), _rgb(right_raw, config)
                        shift_row = shift_col = metric = 0.0
                        status = "pass"
                        if config["phase_correlation_qc"]:
                            shift_row, shift_col, metric = phase_shift(left_rgb, right_rgb)
                            magnitude = float(np.hypot(shift_row, shift_col))
                            status = "pass" if magnitude <= config["registration_pass_px"] else "review" if magnitude <= config["registration_review_px"] else "exclude_training"
                            if metric < 0.05:
                                status = "review_unreliable_metric"
                        else:
                            magnitude = 0.0
                            status = "not_checked"
                        tile_id = f"{source['source_pair_id']}_r{row:06d}_c{col:06d}"
                        folder = pair_folder / tile_id
                        folder.mkdir(parents=True, exist_ok=True)
                        tensor_path = folder / "pair.npz"
                        provenance_path = folder / "source_provenance.json"
                        provenance = {"before_sha256": source["before_sha256"], "after_sha256": source["after_sha256"],
                                      "band_names": config["band_names"], "reflectance_min": config["reflectance_min"],
                                      "reflectance_max": config["reflectance_max"], "row": row, "col": col}
                        if provenance_path.is_file() and json.loads(provenance_path.read_text(encoding="utf-8")) != provenance:
                            raise ValueError(f"Derived tile conflicts with current source/config: {tile_id}")
                        if tensor_path.exists() and not provenance_path.is_file():
                            with np.load(tensor_path) as existing:
                                if not (np.array_equal(existing["before"], np.where(valid, scaling(left_raw, config), 0))
                                        and np.array_equal(existing["after"], np.where(valid, scaling(right_raw, config), 0))
                                        and np.array_equal(existing["valid"], valid)):
                                    raise ValueError(f"Existing derived tensor conflicts with source: {tile_id}")
                        if not tensor_path.exists():
                            left, right = scaling(left_raw, config), scaling(right_raw, config)
                            left[:, ~valid], right[:, ~valid] = 0, 0
                            np.savez_compressed(tensor_path, before=left, after=right, valid=valid)
                        if not provenance_path.exists():
                            provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
                        before_png, after_png = folder / "before.png", folder / "after.png"
                        if not before_png.exists(): Image.fromarray(left_rgb).save(before_png)
                        if not after_png.exists(): Image.fromarray(right_rgb).save(after_png)
                        transform = before.window_transform(window)
                        bounds = rasterio.windows.bounds(window, before.transform)
                        rows.append({"tile_id": tile_id, "source_pair_id": source["source_pair_id"], "source_aoi_id": config.get("source_aoi_id", "unknown-original-aoi"),
                                     "before_year": config.get("before_year", ""), "after_year": config.get("after_year", ""),
                                     "row_offset": row, "column_offset": col, "tile_width": config["tile_size"], "tile_height": config["tile_size"],
                                     "crs": str(before.crs), "transform": json.dumps(list(transform)[:6]), "bounds": json.dumps(list(bounds)),
                                     "before_tensor_path": str(tensor_path), "after_tensor_path": str(tensor_path),
                                     "before_png": str(before_png), "after_png": str(after_png),
                                     "before_geotiff": str(before_path), "after_geotiff": str(aligned_path),
                                     "valid_fraction": fraction, "split": prior.get(tile_id, {}).get("split", "unassigned"), "registration_status": status,
                                     "shift_row_px": shift_row, "shift_col_px": shift_col, "shift_magnitude_px": magnitude, "registration_metric": metric,
                                     "band_names": json.dumps(config["band_names"]), "scaling": json.dumps({"min": config["reflectance_min"], "max": config["reflectance_max"]}),
                                     "source_provider": config["source_provider"], "source_product": config["source_product"], "license_notes": config["license_notes"],
                                     "mask_path": prior.get(tile_id, {}).get("mask_path", ""),
                                     "label_verified": prior.get(tile_id, {}).get("label_verified", "false")})
    if not rows:
        raise ValueError(f"No tiles produced at tile_size={config['tile_size']}; pre-tiled 256 px sources require tile_size=256, or re-tile from larger original GeoTIFFs")
    _write_manifest(rows, output / "manifest.csv")
    with (output / "annotation_queue.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["tile_id", "before_png", "after_png", "mask_path", "annotation_status"])
        writer.writeheader()
        writer.writerows({"tile_id": row["tile_id"], "before_png": row["before_png"], "after_png": row["after_png"],
                          "mask_path": row["mask_path"], "annotation_status": "verified" if row["label_verified"] == "true" else "labelled_pending_verification" if row["mask_path"] else "unlabelled"} for row in rows)
    return rows
