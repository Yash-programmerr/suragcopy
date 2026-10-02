import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
import pytest
from rasterio.transform import from_origin

pytestmark = pytest.mark.skipif(os.getenv("RUN_ML_TESTS") != "1", reason="Run with the local ML environment")


def test_model_shapes_and_local_inference(monkeypatch):
    import torch
    from app.services.change_model import RegionClassifier, SiameseUNet
    from app.services.change_inference import infer_candidates
    from app.services import change_inference

    with TemporaryDirectory() as directory:
        paths = {}
        for name, model in (("detector", SiameseUNet()), ("classifier", RegionClassifier())):
            path = Path(directory) / f"{name}.pt"
            torch.save(model.state_dict(), path)
            paths[name] = (path, sha256(path.read_bytes()).hexdigest())
        artifacts = {
            "detector-v1": SimpleNamespace(storage_path=str(paths["detector"][0]), checksum_sha256=paths["detector"][1]),
            "classifier-v1": SimpleNamespace(storage_path=str(paths["classifier"][0]), checksum_sha256=paths["classifier"][1]),
        }
        monkeypatch.setattr(change_inference, "resolve_storage_path", lambda path: Path(path))
        session = SimpleNamespace(get=lambda _model, key: artifacts[key])
        policy = SimpleNamespace(detector_version="detector-v1", classifier_version="classifier-v1", parameters={"mask_threshold": 0.99, "classifier_temperature": 1.0})
        bands = {name: np.full((64, 64), 0.2, dtype=np.float32) for name in ("B02", "B03", "B04", "B08", "B11", "B12")}
        mask, regions, probabilities, classes = infer_candidates(session, bands, bands, np.ones((64, 64), dtype=bool), from_origin(300000, 2110000, 10, 10), policy)
        assert mask.shape == probabilities.shape == (64, 64)
        assert len(regions) == len(classes)
        assert np.isfinite(probabilities).all()


def test_precision_policy_never_promotes_missing_evidence():
    from app.services.change_inference import decide

    policy = SimpleNamespace(class_thresholds={"construction": 0.9}, parameters={"minimum_quality": 0.8})
    prediction = {"predicted_type": "construction", "class_probabilities": {"construction": 0.99}, "detector_score": 0.95}
    assert decide(prediction, policy, temporal_supported=False, quality_fraction=1)[0] == "uncertain"
    assert decide(prediction, policy, temporal_supported=True, quality_fraction=0.7)[0] == "uncertain"
    assert decide(prediction, policy, temporal_supported=True, quality_fraction=0.9)[0] == "high_priority"
