from shapely.geometry import box

from scripts.evaluate_candidates import evaluate, score_at_threshold


def test_spatial_matching_is_one_to_one_and_thresholded():
    references = [box(0, 0, 10, 10), box(20, 20, 30, 30)]
    candidates = [
        (0.9, box(0, 0, 10, 10)),
        (0.8, box(0, 0, 10, 10)),
        (0.4, box(20, 20, 30, 30)),
    ]
    top = score_at_threshold(candidates, references, 0.9)
    assert (top["tp"], top["fp"], top["fn"], top["precision"], top["recall"]) == (1, 0, 1, 1.0, 0.5)
    all_predictions = score_at_threshold(candidates, references, 0.4)
    assert (all_predictions["tp"], all_predictions["fp"], all_predictions["fn"]) == (2, 1, 0)
    report = evaluate(candidates, references, target_precision=0.9)
    assert report["in_sample_threshold"]["threshold"] == 0.9
    assert report["holdout_required"] is True
