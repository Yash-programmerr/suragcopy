# Contract: `candidate`

**Status:** placeholder — not finalized.

## Purpose

Represents a candidate object/change/detection produced by the AI
pipeline for a given analysis, prior to analyst review.

## Expected rough shape (not final)

- An identifier
- Reference to the parent analysis
- Location/geometry of the candidate
- One or more associated predictions (see `prediction.md`)
- Review status (see `review.md`)

## Open questions for the contracts-definition phase

- How candidates relate 1:1 or 1:many with predictions
- Confidence/ranking representation
