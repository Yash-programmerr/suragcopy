"""Frozen, site-level four-class holdout evaluation."""

from math import sqrt

from shapely.ops import unary_union

CLASSES = ("construction", "clearance", "water_variation", "road_development")
POSITIVE_BUCKETS = {"high_priority"}


def _iou(left, right) -> float:
    overlap = left.intersection(right).area
    union = left.area + right.area - overlap
    return overlap / union if union > 0 else 0.0


def _wilson_interval(successes: int, trials: int, z: float = 1.96) -> tuple[float, float] | None:
    if trials == 0:
        return None
    proportion = successes / trials
    denominator = 1 + z * z / trials
    center = (proportion + z * z / (2 * trials)) / denominator
    radius = z * sqrt(proportion * (1 - proportion) / trials + z * z / (4 * trials * trials)) / denominator
    return center - radius, center + radius


def evaluate_sites(predictions: list[dict], references: list[dict], coverage, *, minimum_iou: float = 0.5, target_precision: float = 0.9, minimum_predictions: int = 50) -> dict:
    """Match sites one-to-one; a wrong type is FP for prediction and FN for truth."""
    unknown = unary_union([row["geometry"] for row in references if row["change_type"] == "unknown"])
    truth = [row for row in references if row["change_type"] in CLASSES]
    included = [row for row in predictions if row["decision_bucket"] in POSITIVE_BUCKETS and row["predicted_type"] in CLASSES and coverage.covers(row["geometry"]) and not row["geometry"].intersects(unknown)]
    adjacency = [sorted(((overlap, j) for j, reference in enumerate(truth) if (overlap := _iou(prediction["geometry"], reference["geometry"])) >= minimum_iou), reverse=True) for prediction in included]
    # Maximum-cardinality bipartite matching avoids a high-IoU pair blocking
    # two otherwise valid site matches. Type is deliberately ignored here.
    matched_truth: dict[int, int] = {}

    def assign(prediction_index: int, visited: set[int]) -> bool:
        for _, reference_index in adjacency[prediction_index]:
            if reference_index in visited:
                continue
            visited.add(reference_index)
            if reference_index not in matched_truth or assign(matched_truth[reference_index], visited):
                matched_truth[reference_index] = prediction_index
                return True
        return False

    for prediction_index in sorted(range(len(included)), key=lambda index: max((overlap for overlap, _ in adjacency[index]), default=0), reverse=True):
        assign(prediction_index, set())
    matched_predictions = set(matched_truth.values())
    matched_references = set(matched_truth)
    matches = [(prediction_index, reference_index, 0.0) for reference_index, prediction_index in matched_truth.items()]
    counts = {name: {"tp": 0, "fp": 0, "fn": 0} for name in CLASSES}
    for prediction_index, reference_index, _ in matches:
        predicted = included[prediction_index]["predicted_type"]
        actual = truth[reference_index]["change_type"]
        if predicted == actual:
            counts[actual]["tp"] += 1
        else:
            counts[predicted]["fp"] += 1
            counts[actual]["fn"] += 1
    for index, row in enumerate(included):
        if index not in matched_predictions:
            counts[row["predicted_type"]]["fp"] += 1
    for index, row in enumerate(truth):
        if index not in matched_references:
            counts[row["change_type"]]["fn"] += 1
    classes = {}
    for name, row in counts.items():
        predicted_count = row["tp"] + row["fp"]
        truth_count = row["tp"] + row["fn"]
        precision = row["tp"] / predicted_count if predicted_count else None
        interval = _wilson_interval(row["tp"], predicted_count)
        classes[name] = {
            **row,
            "predicted_sites": predicted_count,
            "reference_sites": truth_count,
            "precision": precision,
            "recall": row["tp"] / truth_count if truth_count else None,
            "precision_wilson_lower_95": interval[0] if interval else None,
            "precision_wilson_upper_95": interval[1] if interval else None,
            "passed": predicted_count >= minimum_predictions and precision is not None and precision >= target_precision,
        }
    area_km2 = coverage.area / 1_000_000
    return {
        "site_iou": minimum_iou,
        "target_precision": target_precision,
        "minimum_predictions_per_class": minimum_predictions,
        "classes": classes,
        "release_gate_passed": all(row["passed"] for row in classes.values()),
        "evaluated_coverage_km2": area_km2,
        "false_alarms_per_km2": sum(row["fp"] for row in counts.values()) / area_km2 if area_km2 > 0 else None,
        "excluded_unknown_sites": len(references) - len(truth),
        "excluded_predictions": len(predictions) - len(included),
    }
