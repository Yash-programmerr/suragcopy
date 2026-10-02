# Contract: `prediction`

**Status:** placeholder — not finalized.

## Purpose

Represents a model's output/score attached to a candidate — e.g. a
classification, similarity score, or change-detection confidence.

## Expected rough shape (not final)

- An identifier
- Reference to the parent candidate
- Model/version that produced it
- Score/confidence value
- Any supporting metadata the AI team's pipeline emits

## Open questions for the contracts-definition phase

- Exact scoring scale and thresholds
- Multi-model / ensemble prediction representation
