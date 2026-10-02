# Maharashtra Sentinel-2 reference protocol

Status: reference collection pending. No model in this repository has passed the four-class release gate.

## Predeclare areas and splits

Pick geographically separate Maharashtra AOIs for training, calibration, and untouched holdout before any model tuning. Record selection rules, scene IDs, local asset hashes, source and license in a dated manifest. Do not move an AOI between splits after inspecting model errors. Increase the holdout only with new AOIs chosen by the same predeclared rule, never by selecting favorable results. The holdout needs enough reviewed area that each of the four classes can yield at least 50 predicted sites; low support blocks release.

For each AOI, stage several real Sentinel-2 L2A dates, including a before/after pair and any useful intermediate acquisitions. Inspect true-colour and false-colour imagery at native 10 m display scale, SCL cloud and shadow classes, and co-registration. Record unobservable areas as `unknown`; do not infer an exact event date from a gap between acquisitions.

## Label sites and reviewed coverage

Draw a separate polygon around each site with a visibly supported change. The four positive labels are `construction`, `clearance`, `water_variation`, and `road_development`; `unknown` marks ambiguous or unobservable sites. A construction label needs a persistent new built surface or structure visible across the date pair. Clearance needs removal of vegetation or existing cover without a better-supported construction or road label. Water variation needs a changed water extent rather than seasonal/cloud artefact. Road development needs a linear new or widened road corridor. Changes too small to distinguish reliably at 10 m, mixed classes, clouds/shadows, and uncertain alignment are `unknown`.

Draw `coverage` around every area actually reviewed, including unchanged ground. Predictions inside this boundary without a matching positive label count as false alarms. The annotator and an independent reviewer must be distinct people; the reviewer should inspect the imagery without seeing model predictions and resolve disagreements before import. Retain both names, scene IDs, date, source, license, and original GeoJSON in the project record.

Import through `POST /api/v1/projects/{project_id}/reference-sets` with `name`, `aoi_id`, `before_scene_id`, `after_scene_id`, `split`, `coverage` (Polygon or MultiPolygon), `labels` (GeoJSON FeatureCollection), `source`, `license`, and `annotation_protocol`. Each feature needs `site_id`, `change_type`, `annotator`, and `reviewer`. The API validates scene asset checksums and locks the imported set. See `backend/tests/test_pipeline_integration.py` for an exact request example; its synthetic geometry is a plumbing test, not scientific ground truth.

## Release criterion

Train only on training AOIs. Calibrate temperature and class thresholds on calibration AOIs, then freeze model and policy versions. Run each holdout once. Match predictions one-to-one against site polygons at IoU ≥ 0.5. A wrong type counts as a false positive for the predicted class and a false negative for the true class. Report per-class precision, recall, Wilson 95% interval, support, and false alarms per km². Every class must have at least 50 predictions and at least 90% observed precision. Otherwise mark the result experimental. Complete a separate internal-network cold-start test before declaring a validated release.
