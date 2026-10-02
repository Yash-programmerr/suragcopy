"""Snapshot reviewed training-AOI decisions into an optional versioned reranker."""

import argparse
from hashlib import sha256
import json
import re

from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import AnalysisRun, Candidate, CandidatePrediction, Investigation, ModelArtifact, ReferenceSet, Review
from app.services.evaluation import CLASSES


def fit(version: str) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,79}", version):
        raise ValueError("Use a lowercase version identifier")
    with get_sync_session_factory()() as session:
        if session.get(ModelArtifact, version):
            raise ValueError("Reranker version already exists")
        train_aois = set(session.scalars(select(ReferenceSet.aoi_id).where(ReferenceSet.split == "train")).all())
        if not train_aois:
            raise ValueError("Reviewed training reference AOIs are required")
        rows = session.execute(select(Review, CandidatePrediction, Investigation.aoi_id).join(Candidate, Review.candidate_id == Candidate.id).join(CandidatePrediction, CandidatePrediction.candidate_id == Candidate.id).join(AnalysisRun, Candidate.run_id == AnalysisRun.id).join(Investigation, AnalysisRun.investigation_id == Investigation.id).where(Investigation.aoi_id.in_(train_aois)).order_by(Review.candidate_id, Review.created_at.desc())).all()
        latest = {}
        for review, prediction, aoi_id in rows:
            latest.setdefault(review.candidate_id, (review, prediction, aoi_id))
        counts = {name: {"confirmed": 0, "rejected": 0} for name in CLASSES}
        for review, prediction, _ in latest.values():
            if prediction.predicted_type in counts and review.decision in {"confirm", "reject"}:
                counts[prediction.predicted_type]["confirmed" if review.decision == "confirm" else "rejected"] += 1
        if not any(sum(row.values()) for row in counts.values()):
            raise ValueError("No confirmed or rejected model predictions in training AOIs")
        # Beta(2,2) shrinkage avoids extreme multipliers on tiny feedback sets.
        multipliers = {name: (row["confirmed"] + 2) / (sum(row.values()) + 4) for name, row in counts.items()}
        payload = {"schema": "surag-feedback-reranker-v1", "version": version, "training_aoi_ids": sorted(train_aois), "counts": counts, "class_multipliers": multipliers, "candidate_reviews": len(latest), "policy_invariant": "only orders within frozen decision bucket"}
        folder = storage_root() / "models" / "reranker"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{version}.json"
        if path.exists():
            raise FileExistsError(path)
        content = json.dumps(payload, sort_keys=True, indent=2).encode("utf-8")
        path.write_bytes(content)
        session.add(ModelArtifact(version=version, kind="feedback_reranker", storage_path=path.relative_to(storage_root()).as_posix(), checksum_sha256=sha256(content).hexdigest(), metadata_json=payload, status="experimental"))
        session.commit()
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    print(json.dumps(fit(parser.parse_args().version), indent=2))
