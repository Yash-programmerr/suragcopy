# Contract: `analysis_request`

**Status:** placeholder — not finalized.

## Purpose

Represents a request to run an analysis over an Area of Interest (AOI),
submitted by a user via the frontend and processed as a background job.

## Expected rough shape (not final)

- An identifier for the request
- An AOI (geometry / bounding region)
- A time range or set of satellite passes of interest
- Requested analysis type(s)
- Requesting user reference (once auth exists)
- Status (queued / running / complete / failed)

## Open questions for the contracts-definition phase

- AOI representation format (GeoJSON vs custom)
- How multiple analysis types per request are modeled
- Relationship to job records
