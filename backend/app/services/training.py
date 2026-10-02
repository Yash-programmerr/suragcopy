"""Local, resumable paired-raster training with frozen project-scoped references."""
from pathlib import Path
import json
import random
import re
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import Affine
from geoalchemy2.shape import to_shape
from sqlalchemy import select
import torch
from torch import nn

from app.core.database import get_sync_session_factory
from app.core.storage import storage_root, resolve_storage_path
from app.models import ReferenceSet, ReferenceSite, ModelArtifact, DecisionPolicy, Scene, SceneAsset, DatasetVersion
from app.services.raster import grid_spec, project, read_scene, clear_pixels, scene_checksums
from app.services.dataset_utils import identity, digest_file, write_json
from app.services.change_model import CLASSES, MODEL_ARCHITECTURE, SiameseUNet, RegionClassifier, reflectance_stack


def validate_references(session, project_id, reference_ids):
    rows = session.scalars(select(ReferenceSet).where(ReferenceSet.id.in_(reference_ids), ReferenceSet.project_id == project_id, ReferenceSet.split == "train").order_by(ReferenceSet.id)).all()
    if len(rows) != len(set(reference_ids)) or not rows:
        raise ValueError("Training requires explicit train reference IDs owned by the selected project")
    classes = set(session.scalars(select(ReferenceSite.change_type).where(ReferenceSite.reference_set_id.in_(reference_ids))).all())
    if not set(CLASSES).issubset(classes):
        raise ValueError("Reviewed training references must include all four change types")
    verified_files = set()
    def verify_scene(scene_id):
        scene = session.get(Scene, scene_id)
        if scene.manifest.get("members"):
            for member_id in scene.manifest["members"]:
                verify_scene(member_id)
            return
        cog = scene.manifest.get("multiband_cog")
        if cog:
            if cog["path"] not in verified_files:
                if digest_file(resolve_storage_path(cog["path"])) != cog["sha256"]:
                    raise ValueError("Training COG bytes changed after reference publication")
                verified_files.add(cog["path"])
            return
        for asset in session.scalars(select(SceneAsset).where(SceneAsset.scene_id == scene_id)):
            if asset.storage_path not in verified_files:
                if digest_file(resolve_storage_path(asset.storage_path)) != asset.checksum_sha256:
                    raise ValueError("Training raster bytes changed after reference publication")
                verified_files.add(asset.storage_path)
    for reference in rows:
        actual = {"before": scene_checksums(session, reference.before_scene_id), "after": scene_checksums(session, reference.after_scene_id)}
        if actual != reference.scene_checksums:
            raise ValueError("A frozen reference scene checksum changed")
        verify_scene(reference.before_scene_id)
        verify_scene(reference.after_scene_id)
    return rows


def sample_windows(session, reference):
    coverage = to_shape(reference.coverage)
    crs = session.get(Scene, reference.before_scene_id).crs
    grid = grid_spec(coverage, crs)
    base = Affine(*grid["transform"])
    for row in range(0, grid["height"], 224):
        for col in range(0, grid["width"], 224):
            affine = base * Affine.translation(col, row)
            inside = rasterize([(project(coverage, "EPSG:4326", crs), 1)], out_shape=(256, 256), transform=affine).astype(bool)
            if inside.mean() >= .9:
                yield crs, affine, inside


def tensors(session, reference, sample):
    crs, affine, inside = sample
    before = read_scene(session, reference.before_scene_id, affine, (256, 256), crs)
    after = read_scene(session, reference.after_scene_id, affine, (256, 256), crs)
    quality = inside & clear_pixels(before) & clear_pixels(after)
    sites = session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id)).all()
    shapes = [(project(to_shape(s.geometry), "EPSG:4326", crs), CLASSES.index(s.change_type) + 1 if s.change_type in CLASSES else 255) for s in sites]
    labels = rasterize(shapes, out_shape=(256, 256), transform=affine, fill=0, dtype="uint8") if shapes else np.zeros((256, 256), dtype="uint8")
    quality &= labels != 255
    if quality.mean() < .9:
        return None
    return reflectance_stack(before), reflectance_stack(after), ((labels > 0) & (labels != 255)).astype("float32"), quality.astype("float32"), labels


def _batch(session, samples, rng, augment):
    batch = []
    for reference, sample in samples:
        item = tensors(session, reference, sample)
        if item is None:
            continue
        a, b, target, quality, labels = item
        # Same spatial augmentation for both dates, labels and validity.
        turns = int(rng.integers(4)) if augment else 0
        a, b = np.rot90(a, turns, axes=(-2, -1)).copy(), np.rot90(b, turns, axes=(-2, -1)).copy()
        target, quality, labels = (np.rot90(v, turns).copy() for v in (target, quality, labels))
        available = [index for index in range(5) if np.any((labels == index) & (quality > 0))]
        chosen = available[int(rng.integers(len(available)))]
        candidates = np.argwhere((labels == chosen) & (quality > 0))
        row, col = candidates[int(rng.integers(len(candidates)))]
        # The classifier sees a center-specific 64px crop, not a whole-patch majority label.
        def crop(v):
            padded = np.pad(v, ((0, 0), (32, 32), (32, 32)))
            return padded[:, row:row + 64, col:col + 64]
        batch.append((a, b, target[None], quality[None], crop(a), crop(b), 4 if chosen == 0 else chosen - 1))
    if not batch:
        return None
    return [torch.from_numpy(np.stack([item[i] for item in batch])) for i in range(7)]


def train(version, epochs, device, seed, *, project_id, reference_ids, checkpoint_path=None, progress=lambda *args: None, frozen_checksums=None, frozen_datasets=None, frozen_labels=None):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,79}", version):
        raise ValueError("Invalid model version")
    destination = storage_root() / "models" / "change" / version
    checkpoint = Path(checkpoint_path) if checkpoint_path else destination / "checkpoint.pt"
    destination.mkdir(parents=True, exist_ok=True)
    with get_sync_session_factory()() as session:
        if session.get(ModelArtifact, f"{version}-change_detector"):
            raise ValueError("Model version already registered")
        references = validate_references(session, project_id, reference_ids)
        checksums = {r.id: r.checksum_sha256 for r in references}
        if frozen_checksums is not None and checksums != frozen_checksums:
            raise ValueError("Training reference snapshot changed")
        from app.services.reference_snapshot import label_checksums
        labels = label_checksums(session, references)
        if frozen_labels is not None and labels != frozen_labels:
            raise ValueError("Reviewed label geometries or classes changed after training request")
        if frozen_datasets is not None:
            versions = session.scalars(select(DatasetVersion).where(DatasetVersion.id.in_(frozen_datasets))).all()
            actual_datasets = {row.id: row.checksum for row in versions}
            if actual_datasets != frozen_datasets:
                raise ValueError("Frozen dataset version changed")
            if any(identity(row.manifest) != row.checksum for row in versions):
                raise ValueError("Frozen dataset manifest bytes changed")
        build = {path.name: digest_file(path) for path in (Path(__file__), Path(__file__).with_name("raster.py"), Path(__file__).with_name("change_model.py"))}
        signature = identity({"project": project_id, "datasets": frozen_datasets, "references": checksums, "labels": labels, "seed": seed, "epochs": epochs, "architecture": MODEL_ARCHITECTURE, "build": build})
        samples = [(reference, sample) for reference in references for sample in sample_windows(session, reference)]
        if not samples:
            raise ValueError("Reviewed coverage contains no full training windows")
        # Validation uses whole spatial blocks within the train split, never calibration or holdout.
        def block(item):
            r = to_shape(item[0].coverage).centroid
            return (int(r.x * 10), int(r.y * 10))
        blocks = sorted({block(item) for item in samples})
        if len(blocks) < 2:
            raise ValueError("At least two geographically separate train blocks are required for internal validation")
        validation_blocks = set(sorted(blocks, key=lambda b: identity([seed, b]))[:max(1, len(blocks) // 10)])
        training = [item for item in samples if block(item) not in validation_blocks]
        validation = [item for item in samples if block(item) in validation_blocks]
        train_classes = set(session.scalars(select(ReferenceSite.change_type).where(ReferenceSite.reference_set_id.in_({r.id for r, _ in training}))))
        if not set(CLASSES).issubset(train_classes):
            raise ValueError("All four classes must remain supported after the internal validation split")
        torch.manual_seed(seed)
        rng = np.random.default_rng(seed)
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cuda" and not torch.cuda.is_available():
            raise ValueError("CUDA requested but not available in this worker")
        detector, classifier = SiameseUNet().to(device), RegionClassifier().to(device)
        optimizer = torch.optim.AdamW([*detector.parameters(), *classifier.parameters()], lr=.001)
        scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda")
        start_epoch, best_loss, history = 0, float("inf"), []
        if checkpoint.exists():
            saved = torch.load(checkpoint, map_location=device, weights_only=False)  # only server-created local checkpoint
            if saved["signature"] != signature:
                raise ValueError("Checkpoint does not match frozen training inputs")
            detector.load_state_dict(saved["detector"])
            classifier.load_state_dict(saved["classifier"])
            optimizer.load_state_dict(saved["optimizer"])
            scaler.load_state_dict(saved["scaler"])
            rng.bit_generator.state = saved["numpy_rng"]
            torch.set_rng_state(saved["torch_rng"].cpu())
            if device == "cuda" and saved.get("cuda_rng"):
                torch.cuda.set_rng_state_all(saved["cuda_rng"])
            start_epoch, best_loss, history = saved["epoch"], saved["best_loss"], saved["history"]
            best_path = destination / "best.pt"
            if saved.get("best_weights") and (not best_path.exists() or digest_file(best_path) != saved.get("best_sha256")):
                recovered = destination / "best.recovered.part"
                torch.save(saved["best_weights"], recovered)
                recovered.replace(best_path)
        batch_size, accumulation = (2 if device == "cuda" else 1), 4
        for epoch in range(start_epoch, epochs):
            detector.train(); classifier.train()
            rng.shuffle(training)
            losses, steps, cursor = [], 0, 0
            optimizer.zero_grad(set_to_none=True)
            while cursor < len(training):
                progress("training", epoch / epochs, {"epoch": epoch + 1, "epochs": epochs, "samples_done": cursor})
                batch = _batch(session, training[cursor:cursor + batch_size], rng, True)
                if batch is None:
                    cursor += batch_size
                    continue
                try:
                    a, b, target, quality, ca, cb, label = [v.to(device) for v in batch]
                    with torch.autocast(device_type=device, enabled=device == "cuda"):
                        raw = nn.functional.binary_cross_entropy_with_logits(detector(a, b), target, reduction="none", pos_weight=torch.tensor(5., device=device))
                        loss = (raw * quality).sum() / quality.sum().clamp_min(1) + nn.functional.cross_entropy(classifier(ca, cb), label.long())
                    scaler.scale(loss / accumulation).backward()
                    steps += 1
                    if steps % accumulation == 0 or cursor + batch_size >= len(training):
                        scaler.step(optimizer); scaler.update(); optimizer.zero_grad(set_to_none=True)
                    losses.append(float(loss.detach().cpu()))
                    cursor += batch_size
                except torch.cuda.OutOfMemoryError:
                    optimizer.zero_grad(set_to_none=True)
                    torch.cuda.empty_cache()
                    if batch_size == 1:
                        raise RuntimeError("GPU memory exhausted at batch size 1; resume with CPU") from None
                    batch_size = 1
                    steps = 0
            if not losses:
                raise ValueError("No training windows satisfy the joint clear/label quality gate")
            detector.eval(); classifier.eval()
            valid_losses = []
            with torch.inference_mode():
                for item in validation:
                    progress("validation", (epoch + .9) / epochs, {"epoch": epoch + 1})
                    batch = _batch(session, [item], np.random.default_rng(seed), False)
                    if batch is None: continue
                    a, b, target, quality, ca, cb, label = [v.to(device) for v in batch]
                    raw = nn.functional.binary_cross_entropy_with_logits(detector(a, b), target, reduction="none")
                    loss = (raw * quality).sum() / quality.sum().clamp_min(1) + nn.functional.cross_entropy(classifier(ca, cb), label.long())
                    valid_losses.append(float(loss.cpu()))
            if not valid_losses:
                raise ValueError("No independent internal-validation windows passed quality checks")
            value = float(np.mean(valid_losses))
            history.append({"epoch": epoch + 1, "training_loss": float(np.mean(losses)), "validation_loss": value})
            if value < best_loss:
                best_loss = value
                best_temporary = destination / "best.pt.part"
                torch.save({"detector": detector.state_dict(), "classifier": classifier.state_dict()}, best_temporary)
                best_temporary.replace(destination / "best.pt")
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            temporary = checkpoint.with_suffix(".part")
            torch.save({"signature": signature, "epoch": epoch + 1, "best_loss": best_loss, "history": history, "detector": detector.state_dict(), "classifier": classifier.state_dict(), "best_weights": torch.load(destination / "best.pt", map_location="cpu", weights_only=True), "best_sha256": digest_file(destination / "best.pt"), "optimizer": optimizer.state_dict(), "scaler": scaler.state_dict(), "numpy_rng": rng.bit_generator.state, "torch_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state_all() if device == "cuda" else None}, temporary)
            temporary.replace(checkpoint)
            progress("checkpoint", (epoch + 1) / epochs, history[-1])
        best = torch.load(destination / "best.pt", map_location="cpu", weights_only=True)
        artifacts = {}
        for kind, key in (("change_detector", "detector"), ("change_classifier", "classifier")):
            path = destination / f"{kind}.pt"
            torch.save(best[key], path)
            artifacts[kind] = {"path": path.relative_to(storage_root()).as_posix(), "sha256": digest_file(path)}
        metadata = {"architecture": MODEL_ARCHITECTURE, "project_id": project_id, "version": version, "classes": list(CLASSES), "training_reference_checksums": list(checksums.values()), "training_label_checksums": labels, "dataset_version_checksums": frozen_datasets or {}, "build_checksums": build, "reference_ids": reference_ids,
                    "training_sources": [{"reference_checksum_sha256": r.checksum_sha256, "source": r.source, "license": r.license, "scene_checksums": r.scene_checksums} for r in references],
                    "seed": seed, "epochs": epochs, "device": device, "framework": f"PyTorch {torch.__version__}", "input_contract": "surag-s2-v2-six-band-reflectance", "validation_blocks": [list(b) for b in validation_blocks], "history": history, "artifacts": artifacts,
                    "license": "Internal evaluation; input-data license obligations retained", "scientific_status": "experimental_unvalidated"}
        write_json(destination / "provenance.json", metadata)
        (destination / "license.txt").write_text(metadata["license"])
        for kind, artifact in artifacts.items():
            session.add(ModelArtifact(version=f"{version}-{kind}", kind=kind, storage_path=artifact["path"], checksum_sha256=artifact["sha256"], metadata_json=metadata, status="experimental"))
        session.flush()
        session.add(DecisionPolicy(version=f"{version}-provisional", detector_version=f"{version}-change_detector", classifier_version=f"{version}-change_classifier", class_thresholds={name: .5 for name in CLASSES}, parameters={"mask_threshold": .5, "minimum_quality": .8, "classifier_temperature": 1., "stage": "calibration_data_collection", "project_id": project_id}, status="experimental"))
        session.commit()
        return metadata
