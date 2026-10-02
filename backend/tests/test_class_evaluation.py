from shapely.geometry import box

from app.services.evaluation import evaluate_sites


def _prediction(site, geometry, kind, bucket="high_priority"):
    return {"id": site, "geometry": geometry, "predicted_type": kind, "decision_bucket": bucket}


def _truth(site, geometry, kind):
    return {"site_id": site, "geometry": geometry, "change_type": kind}


def test_wrong_type_counts_false_positive_and_false_negative():
    coverage = box(0, 0, 1000, 1000)
    predictions = [_prediction("a", box(0, 0, 10, 10), "construction"), _prediction("b", box(20, 20, 30, 30), "road_development")]
    truth = [_truth("a", box(0, 0, 10, 10), "construction"), _truth("b", box(20, 20, 30, 30), "water_variation")]
    result = evaluate_sites(predictions, truth, coverage)
    assert result["classes"]["construction"]["tp"] == 1
    assert result["classes"]["road_development"]["fp"] == 1
    assert result["classes"]["water_variation"]["fn"] == 1
    assert result["release_gate_passed"] is False


def test_support_gate_cannot_pass_with_one_correct_site():
    geometry = box(0, 0, 10, 10)
    result = evaluate_sites([_prediction("a", geometry, "construction")], [_truth("a", geometry, "construction")], box(-10, -10, 100, 100))
    assert result["classes"]["construction"]["precision"] == 1.0
    assert result["classes"]["construction"]["passed"] is False


def test_suppressed_and_unknown_areas_are_excluded():
    coverage = box(0, 0, 100, 100)
    predictions = [_prediction("a", box(0, 0, 10, 10), "construction", "suppressed"), _prediction("b", box(20, 20, 30, 30), "construction")]
    truth = [_truth("unknown", box(20, 20, 30, 30), "unknown")]
    result = evaluate_sites(predictions, truth, coverage)
    assert result["excluded_predictions"] == 2
    assert result["classes"]["construction"]["predicted_sites"] == 0


def test_matching_maximizes_number_of_sites_before_iou():
    coverage = box(-10, -10, 30, 30)
    truth = [_truth("a", box(0, 0, 10, 10), "construction"), _truth("b", box(4, 0, 14, 10), "construction")]
    predictions = [_prediction("a", box(1, 0, 11, 10), "construction"), _prediction("b", box(-2, 0, 8, 10), "construction")]
    result = evaluate_sites(predictions, truth, coverage)
    assert result["classes"]["construction"]["tp"] == 2
    assert result["classes"]["construction"]["precision_wilson_upper_95"] is not None
