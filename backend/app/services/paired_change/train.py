"""Label-gated Siamese U-Net training with group-held validation/test."""

from __future__ import annotations

import csv
from hashlib import sha256
import json
from pathlib import Path
import random

import numpy as np
import torch
from torch.nn import functional as F

from app.services.change_model import SiameseUNet
from .dataset import group_split, labelled_rows, load_item, read_manifest


def counts(probability: np.ndarray, target: np.ndarray, valid: np.ndarray, threshold: float) -> tuple[int, int, int]:
    positive = (probability >= threshold) & valid
    truth = (target > 0) & valid
    return int((positive & truth).sum()), int((positive & ~truth).sum()), int((~positive & truth).sum())


def metrics(tp: int, fp: int, fn: int) -> dict:
    return {"tp": tp, "fp": fp, "fn": fn,
            "iou": tp / (tp + fp + fn) if tp + fp + fn else 1.0,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0,
            "precision": tp / (tp + fp) if tp + fp else 1.0,
            "recall": tp / (tp + fn) if tp + fn else 1.0}


def loss_fn(logits, target, valid, pos_weight: float):
    quality = valid[:, None].float()
    target = target[:, None].float()
    bce = F.binary_cross_entropy_with_logits(logits, target, reduction="none", pos_weight=torch.tensor(pos_weight, device=logits.device))
    bce = (bce * quality).sum() / quality.sum().clamp_min(1)
    probability = torch.sigmoid(logits) * quality
    intersection = (probability * target).sum()
    dice = 1 - (2 * intersection + 1) / (probability.sum() + (target * quality).sum() + 1)
    return .5 * bce + .5 * dice


def train(manifest: Path, output: Path, *, epochs: int = 50, batch_size: int = 2, lr: float = .001,
          weight_decay: float = .0001, pos_weight: float = 1, base_channels: int = 16,
          seed: int = 42, device: str = "auto", thresholds: tuple[float, ...] = tuple(np.arange(.2, .801, .05))) -> dict:
    rows = labelled_rows(read_manifest(manifest))
    rows = group_split(rows, seed)
    if (output / "best.pt").exists() or (output / "last.pt").exists():
        raise FileExistsError(f"Checkpoint directory already contains a run: {output}; use a fresh output directory")
    output.mkdir(parents=True, exist_ok=True)
    with (output / "split.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["tile_id", "source_aoi_id", "split"])
        writer.writeheader()
        writer.writerows({key: row.get(key, "") for key in writer.fieldnames} for row in rows)
    if epochs < 1 or batch_size < 1 or not thresholds or any(not 0 < t < 1 for t in thresholds):
        raise ValueError("Invalid training parameters")
    torch.manual_seed(seed)
    rng = random.Random(seed)
    device = "cuda" if device == "auto" and torch.cuda.is_available() else "cpu" if device == "auto" else device
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA requested but unavailable")
    channels = load_item(rows[0])[0].shape[0]
    model = SiameseUNet(channels, base_channels).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda")
    train_rows = [row for row in rows if row["split"] == "train"]
    val_rows = [row for row in rows if row["split"] == "validation"]
    if not train_rows or not val_rows or not [row for row in rows if row["split"] == "test"]:
        raise ValueError("Train, validation and test each need an independent source AOI")
    for split_name in ("train", "validation", "test"):
        has_positive = False
        for row in rows:
            if row["split"] == split_name:
                _, _, target, valid = load_item(row)
                has_positive |= bool(((target > 0) & valid).any())
        if not has_positive:
            raise ValueError(f"{split_name} contains no valid positive change pixels; metrics or training would be misleading")
    manifest_hash = sha256(manifest.read_bytes()).hexdigest()
    best_f1 = -1.0
    best_result = {}
    for epoch in range(1, epochs + 1):
        rng.shuffle(train_rows)
        model.train()
        losses = []
        for offset in range(0, len(train_rows), batch_size):
            items = [load_item(row, augment=True, rng=rng) for row in train_rows[offset:offset + batch_size]]
            a, b, mask, valid = (torch.from_numpy(np.stack([item[index] for item in items])).to(device) for index in range(4))
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type=device, enabled=device == "cuda"):
                loss = loss_fn(model(a, b), mask, valid, pos_weight)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            losses.append(float(loss.detach().cpu()))
        model.eval()
        totals = {float(t): np.zeros(3, dtype=np.int64) for t in thresholds}
        with torch.inference_mode():
            for row in val_rows:
                a, b, target, valid = load_item(row)
                probability = torch.sigmoid(model(torch.from_numpy(a[None]).to(device), torch.from_numpy(b[None]).to(device)))[0, 0].cpu().numpy()
                for t in thresholds:
                    totals[float(t)] += counts(probability, target, valid, float(t))
        scores = {t: metrics(*map(int, value)) for t, value in totals.items()}
        selected = max(scores, key=lambda t: (scores[t]["f1"], -t))
        info = {"epoch": epoch, "architecture": "shared-encoder-siamese-unet-absolute-difference", "in_channels": channels,
                "base_channels": base_channels, "input_bands": json.loads(rows[0]["band_names"]), "normalisation": json.loads(rows[0]["scaling"]),
                "manifest_sha256": manifest_hash, "selected_threshold": selected, "validation_metrics": scores[selected],
                "validation_threshold_sweep": scores, "train_loss": float(np.mean(losses)), "split_counts": {key: sum(row["split"] == key for row in rows) for key in ("train", "validation", "test")},
                "training": {"epochs": epochs, "batch_size": batch_size, "lr": lr, "weight_decay": weight_decay, "pos_weight": pos_weight, "seed": seed}}
        artifact = {"model_state": model.state_dict(), "optimizer_state": optimizer.state_dict(), "metadata": info}
        torch.save(artifact, output / "last.pt")
        if scores[selected]["f1"] > best_f1:
            best_f1 = scores[selected]["f1"]
            best_result = info
            torch.save(artifact, output / "best.pt")
            (output / "best_metrics.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        print(f"epoch={epoch} loss={info['train_loss']:.4f} val_f1={scores[selected]['f1']:.4f} threshold={selected:.2f}", flush=True)
    # Freeze the validation-selected threshold before reading the held-out test.
    best_artifact = torch.load(output / "best.pt", map_location="cpu", weights_only=True)
    model.load_state_dict(best_artifact["model_state"], strict=True)
    model.eval()
    test_counts = np.zeros(3, dtype=np.int64)
    with torch.inference_mode():
        for row in rows:
            if row["split"] != "test":
                continue
            a, b, target, valid = load_item(row)
            probability = torch.sigmoid(model(torch.from_numpy(a[None]).to(device), torch.from_numpy(b[None]).to(device)))[0, 0].cpu().numpy()
            test_counts += counts(probability, target, valid, float(best_result["selected_threshold"]))
    held_out = {"threshold_fixed_from_validation": best_result["selected_threshold"],
                "test_metrics": metrics(*map(int, test_counts)), "dataset_manifest_sha256": manifest_hash}
    (output / "test_metrics.json").write_text(json.dumps(held_out, indent=2) + "\n", encoding="utf-8")
    return best_result | {"held_out_test": held_out}
