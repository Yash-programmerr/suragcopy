"""Offline spatial evaluation of one analysis against analyst-curated GeoJSON.

Reference GeoJSON must contain one Polygon/MultiPolygon feature per real change
site in EPSG:4326. Any suggested threshold is in-sample and needs a separate
holdout before deployment.
"""

import argparse
import json
from pathlib import Path

from geoalchemy2.shape import to_shape
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.models import AnalysisRun, Candidate


_PROJECT = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def _iou(left, right) -> float:
    intersection = left.intersection(right).area
    union = left.area + right.area - intersection
    return intersection / union if union > 0 else 0.0


def score_at_threshold(candidates: list[tuple[float, object]], references: list, threshold: float, minimum_iou: float = 0.5) -> dict:
    selected = [(score, polygon) for score, polygon in candidates if score >= threshold]
    pairs = sorted(
        ((overlap, candidate_index, reference_index)
         for candidate_index, (_, candidate) in enumerate(selected)
         for reference_index, reference in enumerate(references)
         if (overlap := _iou(candidate, reference)) >= minimum_iou),
        reverse=True,
    )
    matched_candidates, matched_references = set(), set()
    for _, candidate_index, reference_index in pairs:
        if candidate_index not in matched_candidates and reference_index not in matched_references:
            matched_candidates.add(candidate_index)
            matched_references.add(reference_index)
    tp = len(matched_candidates)
    fp = len(selected) - tp
    fn = len(references) - tp
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall}


def evaluate(candidates: list[tuple[float, object]], references: list, target_precision: float = 0.9, minimum_iou: float = 0.5) -> dict:
    thresholds = sorted({score for score, _ in candidates}, reverse=True)
    points = [score_at_threshold(candidates, references, threshold, minimum_iou) for threshold in thresholds]
    eligible = [point for point in points if point["tp"] > 0 and point["precision"] is not None and point["precision"] >= target_precision]
    selected = max(eligible, key=lambda point: (point["recall"], point["precision"], point["threshold"])) if eligible else None
    return {"reference_sites": len(references), "candidate_sites": len(candidates), "minimum_iou": minimum_iou, "target_precision": target_precision, "in_sample_threshold": selected, "curve": points, "holdout_required": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--labels", required=True, type=Path)
    parser.add_argument("--target-precision", type=float, default=0.9)
    parser.add_argument("--minimum-iou", type=float, default=0.5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 0 < args.target_precision <= 1 or not 0 < args.minimum_iou <= 1:
        parser.error("Precision and IoU must be in (0, 1]")
    labels = json.loads(args.labels.read_text(encoding="utf-8"))
    if labels.get("type") != "FeatureCollection" or not labels.get("features"):
        parser.error("Labels must be a nonempty GeoJSON FeatureCollection")
    references = [transform(_PROJECT, shape(feature["geometry"])) for feature in labels["features"]]
    if any(polygon.is_empty or not polygon.is_valid or polygon.geom_type not in {"Polygon", "MultiPolygon"} for polygon in references):
        parser.error("Labels must contain valid polygon geometries")
    with get_sync_session_factory()() as session:
        run = session.get(AnalysisRun, args.run_id)
        if not run or run.status != "completed":
            parser.error("Analysis run must exist and be completed")
        rows = session.scalars(select(Candidate).where(Candidate.run_id == run.id)).all()
        candidates = [(row.change_score, transform(_PROJECT, to_shape(row.geometry))) for row in rows]
    report = {"analysis_id": args.run_id, "labels_file": str(args.labels.resolve()), **evaluate(candidates, references, args.target_precision, args.minimum_iou)}
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
