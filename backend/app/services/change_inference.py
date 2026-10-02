"""Checksum-verified local model inference and precision-first decisions."""

import numpy as np
import rasterio
from rasterio.features import rasterize, shapes
from shapely.geometry import shape

from app.core.storage import resolve_storage_path
from app.models import DecisionPolicy, ModelArtifact
from app.services.change_model import CLASSES, RegionClassifier, SiameseUNet, crop_pair, reflectance_stack, sliding_window_probabilities, verified_load


def infer_candidates(session, before, after, valid, grid_transform, policy: DecisionPolicy, minimum_pixels: int = 9):
    detector_artifact = session.get(ModelArtifact, policy.detector_version)
    classifier_artifact = session.get(ModelArtifact, policy.classifier_version)
    if not detector_artifact or not classifier_artifact:
        raise RuntimeError("Policy references missing model artifacts")
    detector = verified_load(SiameseUNet(), resolve_storage_path(detector_artifact.storage_path), detector_artifact.checksum_sha256, "cpu")
    classifier = verified_load(RegionClassifier(), resolve_storage_path(classifier_artifact.storage_path), classifier_artifact.checksum_sha256, "cpu")
    left, right = reflectance_stack(before), reflectance_stack(after)
    probabilities = sliding_window_probabilities(detector, left, right)
    probabilities[~valid] = 0
    threshold = float(policy.parameters.get("mask_threshold", 0.5))
    if not 0 < threshold < 1:
        raise RuntimeError("Policy mask threshold must be in (0, 1)")
    binary = (probabilities >= threshold) & valid
    regions = []
    for geometry, value in shapes(binary.astype(np.uint8), mask=binary, transform=grid_transform):
        if value != 1:
            continue
        polygon = shape(geometry)
        if polygon.area < minimum_pixels * abs(grid_transform.a * grid_transform.e):
            continue
        region_mask = rasterize([(geometry, 1)], out_shape=binary.shape, transform=grid_transform, fill=0).astype(bool)
        regions.append((polygon, float(probabilities[region_mask].mean())))
    regions.sort(key=lambda row: row[1], reverse=True)
    regions = regions[:500]
    clean_mask = rasterize([(polygon.__geo_interface__, 1) for polygon, _ in regions], out_shape=binary.shape, transform=grid_transform, fill=0, dtype="uint8") if regions else np.zeros(binary.shape, dtype=np.uint8)
    output = []
    import torch
    temperature = float(policy.parameters.get("classifier_temperature", 1.0))
    if temperature <= 0:
        raise RuntimeError("Classifier temperature must be positive")
    with torch.inference_mode():
        for polygon, detector_score in regions:
            center = polygon.representative_point()
            row, col = rasterio.transform.rowcol(grid_transform, center.x, center.y)
            crop_before, crop_after = crop_pair(left, right, row, col)
            logits = classifier(torch.from_numpy(crop_before[None]), torch.from_numpy(crop_after[None]))[0] / temperature
            probabilities_class = torch.softmax(logits, dim=0).numpy()
            class_index = int(np.argmax(probabilities_class))
            predicted = CLASSES[class_index] if class_index < len(CLASSES) else "unknown"
            class_probabilities = {name: float(probabilities_class[index]) for index, name in enumerate(CLASSES)}
            class_probabilities["no_change"] = float(probabilities_class[len(CLASSES)])
            output.append({"predicted_type": predicted, "class_probabilities": class_probabilities, "detector_score": detector_score})
    return clean_mask, regions, probabilities, output


def decide(prediction: dict, policy: DecisionPolicy, *, temporal_supported: bool, quality_fraction: float) -> tuple[str, float]:
    predicted = prediction["predicted_type"]
    probability = prediction["class_probabilities"].get(predicted, 0.0)
    if predicted not in CLASSES or quality_fraction < float(policy.parameters.get("minimum_quality", 0.8)) or not temporal_supported:
        return "uncertain", probability * prediction["detector_score"]
    threshold = float(policy.class_thresholds[predicted])
    return ("high_priority" if probability >= threshold else "suppressed"), probability * prediction["detector_score"]
