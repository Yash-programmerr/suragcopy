"""Train the local detector/classifier strictly from locked training reference sets."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
import rasterio
from rasterio.features import rasterize
from shapely.ops import transform
from geoalchemy2.shape import to_shape
from pyproj import Transformer
from sqlalchemy import select
import torch
from torch import nn

from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import DecisionPolicy, ModelArtifact, ReferenceSet, ReferenceSite
from app.services.change_model import CLASSES, MODEL_ARCHITECTURE, RegionClassifier, SiameseUNet, crop_pair, reflectance_stack
from app.workers.analysis_tasks import _grid, _read_scene

_METERS = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def _sample_centers(session, reference: ReferenceSet, transform_grid, valid, label_mask, rng):
    sites = session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id)).all()
    positive = []
    for site in sites:
        if site.change_type not in CLASSES:
            continue
        point = transform(_METERS, to_shape(site.geometry)).representative_point()
        row, col = rasterio.transform.rowcol(transform_grid, point.x, point.y)
        if 0 <= row < valid.shape[0] and 0 <= col < valid.shape[1] and valid[row, col]:
            positive.append((row, col, CLASSES.index(site.change_type)))
    negatives = np.argwhere(valid & (label_mask == 0))
    if len(negatives):
        chosen = negatives[rng.choice(len(negatives), size=min(max(1, len(positive)), len(negatives)), replace=False)]
        positive += [(int(row), int(col), len(CLASSES)) for row, col in chosen]
    rng.shuffle(positive)
    return positive


def _crop(array, row, col, size, fill=0):
    if array.ndim == 2:
        padded = np.pad(array, ((size, size), (size, size)), constant_values=fill)
        row, col = row + size, col + size
        return padded[row - size // 2:row + size // 2, col - size // 2:col + size // 2]
    padded = np.pad(array, ((0, 0), (size, size), (size, size)), constant_values=fill)
    row, col = row + size, col + size
    return padded[:, row - size // 2:row + size // 2, col - size // 2:col + size // 2]


def train(version: str, epochs: int, device: str, seed: int) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,79}", version):
        raise ValueError("Version must be lowercase letters, digits, dots, hyphens, or underscores")
    folder = storage_root() / "models" / "change" / version
    if folder.exists():
        raise FileExistsError(f"Model version already exists: {folder}")
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    detector, classifier = SiameseUNet().to(device), RegionClassifier().to(device)
    detector.train()
    classifier.train()
    detector_optimizer = torch.optim.AdamW(detector.parameters(), lr=1e-3)
    classifier_optimizer = torch.optim.AdamW(classifier.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda")
    factory = get_sync_session_factory()
    with factory() as session:
        references = session.scalars(select(ReferenceSet).where(ReferenceSet.split == "train").order_by(ReferenceSet.id)).all()
        if not references:
            raise RuntimeError("Import independently reviewed training reference sets first")
        available = {site.change_type for reference in references for site in session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id)).all()}
        if not set(CLASSES).issubset(available):
            raise RuntimeError("Training references must include all four change types")
        checksums = [reference.checksum_sha256 for reference in references]
        training_sources = [{"reference_checksum_sha256": reference.checksum_sha256, "source": reference.source, "license": reference.license, "scene_checksums": reference.scene_checksums} for reference in references]
        for epoch in range(epochs):
            detector_losses, classifier_losses = [], []
            for reference in references:
                aoi = to_shape(reference.coverage)
                grid, shape_grid, inside = _grid(aoi)
                before = _read_scene(session, reference.before_scene_id, grid, shape_grid)
                after = _read_scene(session, reference.after_scene_id, grid, shape_grid)
                valid = inside & np.isin(before["SCL"], [4, 5, 6]) & np.isin(after["SCL"], [4, 5, 6])
                for bands in (before, after):
                    for band in ("B02", "B03", "B04", "B08", "B11", "B12"):
                        valid &= np.isfinite(bands[band])
                sites = session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id)).all()
                class_shapes = [(transform(_METERS, to_shape(site.geometry)).__geo_interface__, CLASSES.index(site.change_type) + 1 if site.change_type in CLASSES else 255) for site in sites]
                label_mask = rasterize(class_shapes, out_shape=shape_grid, transform=grid, fill=0, dtype="uint8") if class_shapes else np.zeros(shape_grid, dtype="uint8")
                valid &= label_mask != 255
                before_stack, after_stack = reflectance_stack(before), reflectance_stack(after)
                for row, col, label in _sample_centers(session, reference, grid, valid, label_mask, rng):
                    a = torch.from_numpy(_crop(before_stack, row, col, 256)[None]).to(device)
                    b = torch.from_numpy(_crop(after_stack, row, col, 256)[None]).to(device)
                    target = torch.from_numpy((_crop(label_mask, row, col, 256) > 0)[None, None].astype(np.float32)).to(device)
                    quality = torch.from_numpy(_crop(valid, row, col, 256)[None, None].astype(np.float32)).to(device)
                    detector_optimizer.zero_grad(set_to_none=True)
                    with torch.autocast(device_type="cuda" if device == "cuda" else "cpu", enabled=device == "cuda"):
                        logits = detector(a, b)
                        per_pixel = nn.functional.binary_cross_entropy_with_logits(logits, target, reduction="none", pos_weight=torch.tensor(5.0, device=device))
                        loss = (per_pixel * quality).sum() / quality.sum().clamp_min(1)
                    scaler.scale(loss).backward()
                    scaler.step(detector_optimizer)
                    scaler.update()
                    detector_losses.append(float(loss.detach().cpu()))
                    crop_a, crop_b = crop_pair(before_stack, after_stack, row, col, 64)
                    ca = torch.from_numpy(crop_a[None]).to(device)
                    cb = torch.from_numpy(crop_b[None]).to(device)
                    classifier_optimizer.zero_grad(set_to_none=True)
                    with torch.autocast(device_type="cuda" if device == "cuda" else "cpu", enabled=device == "cuda"):
                        classification = nn.functional.cross_entropy(classifier(ca, cb), torch.tensor([label], device=device))
                    scaler.scale(classification).backward()
                    scaler.step(classifier_optimizer)
                    scaler.update()
                    classifier_losses.append(float(classification.detach().cpu()))
            print(f"epoch={epoch + 1} detector_loss={np.mean(detector_losses):.4f} classifier_loss={np.mean(classifier_losses):.4f}", flush=True)
    folder.mkdir(parents=True)
    artifacts = {}
    for kind, model in (("change_detector", detector), ("change_classifier", classifier)):
        path = folder / f"{kind}.pt"
        torch.save(model.cpu().state_dict(), path)
        artifacts[kind] = {"path": path.relative_to(storage_root()).as_posix(), "sha256": sha256(path.read_bytes()).hexdigest()}
    metadata = {"architecture": MODEL_ARCHITECTURE, "version": version, "classes": list(CLASSES), "training_reference_checksums": checksums, "training_sources": training_sources, "seed": seed, "epochs": epochs, "framework": f"PyTorch {torch.__version__}", "license": "internal evaluation; review input-data terms before distribution", "artifacts": artifacts, "scientific_status": "experimental_unvalidated"}
    (folder / "provenance.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    (folder / "license.txt").write_text(metadata["license"] + "\n", encoding="utf-8")
    (folder / "checksums.sha256").write_text("".join(f"{item['sha256']}  {kind}.pt\n" for kind, item in artifacts.items()), encoding="utf-8")
    with factory() as session:
        for kind, artifact in artifacts.items():
            session.add(ModelArtifact(version=f"{version}-{kind}", kind=kind, storage_path=artifact["path"], checksum_sha256=artifact["sha256"], metadata_json=metadata, status="experimental"))
        session.flush()
        session.add(DecisionPolicy(version=f"{version}-provisional", detector_version=f"{version}-change_detector", classifier_version=f"{version}-change_classifier", class_thresholds={name: 0.5 for name in CLASSES}, parameters={"mask_threshold": 0.5, "minimum_quality": 0.8, "classifier_temperature": 1.0, "stage": "calibration_data_collection"}, status="experimental"))
        session.commit()
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.epochs < 1:
        parser.error("--epochs must be positive")
    device = ("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
    if device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA was selected but PyTorch cannot access it")
    print(json.dumps(train(args.version, args.epochs, device, args.seed), indent=2))


if __name__ == "__main__":
    main()
