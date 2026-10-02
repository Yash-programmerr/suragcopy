"""Freeze class thresholds using calibration AOIs only; never read holdout labels."""

import argparse
import json
from math import log

from geoalchemy2.shape import to_shape
from pyproj import Transformer
from shapely.ops import transform
from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.models import AnalysisRun, Candidate, CandidatePrediction, DecisionPolicy, Investigation, ReferenceSet, ReferenceSite
from app.services.evaluation import CLASSES, evaluate_sites

_PROJECT = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def _temperature_probabilities(probabilities: dict, temperature: float) -> dict:
    names = (*CLASSES, "no_change")
    weights = {name: max(1e-8, float(probabilities[name])) ** (1 / temperature) for name in names}
    total = sum(weights.values())
    return {name: value / total for name, value in weights.items()}


def calibrate(provisional_version: str, frozen_version: str) -> dict:
    factory = get_sync_session_factory()
    with factory() as session:
        provisional = session.get(DecisionPolicy, provisional_version)
        if not provisional or session.get(DecisionPolicy, frozen_version):
            raise ValueError("Provisional policy must exist and frozen version must be new")
        references = session.scalars(select(ReferenceSet).where(ReferenceSet.split == "calibration").order_by(ReferenceSet.id)).all()
        if not references:
            raise ValueError("Import independent calibration reference sets first")
        groups = []
        for reference in references:
            runs = session.scalars(select(AnalysisRun).join(Investigation).where(Investigation.aoi_id == reference.aoi_id, AnalysisRun.before_scene_id == reference.before_scene_id, AnalysisRun.after_scene_id == reference.after_scene_id, AnalysisRun.status == "completed").order_by(AnalysisRun.created_at.desc())).all()
            run = next((row for row in runs if row.parameters.get("policy_version") == provisional_version), None)
            if not run:
                raise ValueError(f"Run provisional model inference for calibration reference {reference.id}")
            rows = session.execute(select(CandidatePrediction, Candidate).join(Candidate).where(Candidate.run_id == run.id, CandidatePrediction.policy_version == provisional_version)).all()
            if len(rows) != session.query(Candidate).filter(Candidate.run_id == run.id).count():
                raise ValueError(f"Incomplete provisional predictions for {reference.id}")
            truth = [{"geometry": transform(_PROJECT, to_shape(site.geometry)), "change_type": site.change_type} for site in session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == reference.id)).all()]
            predictions = [{"geometry": transform(_PROJECT, to_shape(candidate.geometry)), "probabilities": prediction.class_probabilities, "predicted_type": prediction.predicted_type, "eligible": prediction.decision_bucket != "uncertain"} for prediction, candidate in rows]
            groups.append((transform(_PROJECT, to_shape(reference.coverage)), truth, predictions))
        labeled = []
        for _, truth, predictions in groups:
            for prediction in predictions:
                matches = [(prediction["geometry"].intersection(site["geometry"]).area / max(1e-8, prediction["geometry"].union(site["geometry"]).area), site["change_type"]) for site in truth if site["change_type"] in CLASSES]
                best = max(matches, default=(0.0, "no_change"))
                labeled.append((prediction["probabilities"], best[1] if best[0] >= 0.5 else "no_change"))
        if not labeled:
            raise ValueError("Calibration runs contain no candidates")
        temperatures = [0.5 + index * 0.1 for index in range(26)]
        temperature = min(temperatures, key=lambda candidate: -sum(log(_temperature_probabilities(probs, candidate)[label]) for probs, label in labeled) / len(labeled))
        thresholds = {}
        metrics = {}
        for name in CLASSES:
            scores = sorted({round(_temperature_probabilities(row["probabilities"], temperature)[name], 6) for _, _, predictions in groups for row in predictions if row["predicted_type"] == name}, reverse=True)
            eligible = []
            for threshold in scores:
                tp = fp = fn = 0
                for coverage, truth, predictions in groups:
                    scoped = [{"geometry": row["geometry"], "predicted_type": row["predicted_type"], "decision_bucket": "high_priority" if row["eligible"] and row["predicted_type"] == name and _temperature_probabilities(row["probabilities"], temperature)[name] >= threshold else "suppressed"} for row in predictions]
                    result = evaluate_sites(scoped, truth, coverage)
                    tp += result["classes"][name]["tp"]
                    fp += result["classes"][name]["fp"]
                    fn += result["classes"][name]["fn"]
                support = tp + fp
                precision = tp / support if support else 0
                if support >= 10 and precision >= 0.9:
                    eligible.append((threshold, tp, fp, fn))
            if not eligible:
                raise ValueError(f"No calibration threshold reaches 90% precision with 10 predictions for {name}")
            threshold, tp, fp, fn = max(eligible, key=lambda row: (row[1], -row[2], -row[0]))
            thresholds[name] = threshold
            metrics[name] = {"tp": tp, "fp": fp, "fn": fn, "calibration_precision": tp / (tp + fp), "threshold": threshold}
        parameters = {**provisional.parameters, "classifier_temperature": temperature, "stage": "frozen_calibrated", "calibration_reference_checksums": [row.checksum_sha256 for row in references], "calibration_metrics": metrics}
        session.add(DecisionPolicy(version=frozen_version, detector_version=provisional.detector_version, classifier_version=provisional.classifier_version, class_thresholds=thresholds, parameters=parameters, status="experimental"))
        session.commit()
    return {"version": frozen_version, "temperature": temperature, "thresholds": thresholds, "calibration_metrics": metrics, "holdout_untouched": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provisional", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(json.dumps(calibrate(args.provisional, args.version), indent=2))


if __name__ == "__main__":
    main()
