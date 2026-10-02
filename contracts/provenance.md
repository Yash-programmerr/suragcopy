# Contract: `provenance`

**Status:** placeholder — not finalized.

## Purpose

Represents the audit trail behind a result: which satellite imagery,
model versions, and processing steps contributed to a candidate or
prediction, so results are explainable and traceable.

## Expected rough shape (not final)

- An identifier
- Reference to the candidate/prediction it explains
- Source imagery reference(s)
- Model/pipeline version(s) involved
- Processing timestamp(s)

## Open questions for the contracts-definition phase

- Depth of lineage tracking (raw imagery only vs full pipeline graph)
- Export format for provenance records
