# Predeclared Maharashtra reference splits

Recorded before training or calibrating any change model. These staged extents are seeds for human annotation, not completed reference sets. The four-class holdout remains untouched by model tuning.

| Split | Seed area (EPSG:4326 bbox west, south, east, north) | Staged dates |
|---|---|---|
| Train | `73.105, 19.05, 73.14, 19.09` (43QCB) | 2023-03-03, 2024-03-17, 2025-02-05, 2026-03-02 |
| Train | `72.95, 19.18, 72.99, 19.22` (43QBB) | 2024-03-17, 2025-01-06 |
| Calibration | `73.85, 18.52, 73.89, 18.56` (43QCA) | 2024-03-04, 2025-02-17 |
| Holdout | `74.20, 16.70, 74.24, 16.74` (43QDU) | 2024-03-19, 2025-03-14 |

The first two train areas are pooled because they are nearby. Calibration and holdout are geographically distant from training and each other. Import labels with the matching split through the immutable reference-set API. Do not inspect or relabel the holdout after observing model errors.

The seed holdout is unlikely to provide 50 high-priority predictions for every class. Before model tuning, extend the holdout by a fixed grid of non-overlapping 0.04° × 0.04° cells in southern Maharashtra: longitude from 73.80 to 74.60 and latitude from 16.50 to 17.30, ordered by latitude then longitude, excluding cells that intersect water-only extents or lack two local L2A acquisitions with at least 80% jointly valid SCL pixels. The staged 43QDU seed is one grid cell; include it only once. Stage the earliest cloud-qualified January–March 2024 and 2025 dates covering each other cell, then independently label the full reviewed area. Keep every included cell, including unchanged areas, in the holdout; do not select cells based on predictions. If the fixed grid still yields fewer than 50 predictions for a class, the validated release is blocked until a new prospective evaluation plan and independent reference data exist.

See [the labeling protocol](reference-labeling-protocol.md) for class definitions, unknown handling, review, matching, and the release criterion. This split plan records geographic assignment and prospective expansion only; no scientific accuracy claim follows from staged imagery alone.
