# Contract: `review`

**Status:** placeholder — not finalized.

## Purpose

Represents an analyst's decision on a candidate — the human-in-the-loop
step before results are trusted or exported.

## Expected rough shape (not final)

- An identifier
- Reference to the reviewed candidate
- Reviewer reference (once auth exists)
- Decision (accept / reject / needs-more-info)
- Free-text notes
- Timestamp

## Open questions for the contracts-definition phase

- Whether multiple reviews per candidate are allowed (consensus review)
- Review-state machine and allowed transitions
