# 03 Download Gaia neighbours for the labelled stars

Status: open
Type: task
Blocked by: 01
Gate: HUMAN APPROVAL (about 60 MB, about 2,000 queries to the ESA Gaia archive)
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Branch B can only be trained if neighbour data exists for the 2,524 labelled stars. Today it exists only for the 512 live stars.

## Before running: get approval
Write the estimate in Comments (stars still missing, expected size about 25 KB each) and wait for `APPROVED by <name> <date>`.

## Files
- `backend/validation/ml/fetch_neighbours_labelled.py` (new; may import `backend/app/science/sky.py` but must not edit it).
- Output: `backend/data/ml/neighbours/<tid>.json` (gitignored).
- `.gitignore`: append `backend/data/ml/` only.

## Steps
1. List the distinct `tid` and Gaia `source_id` from the labelled CSV. Skip stars already in `backend/data/sky_cache/<tic>/neighbours.json`.
2. For each remaining star, query the ESA Gaia archive TAP (`https://gea.esac.esa.int/tap-server/tap/sync`) for sources brighter than G=19 within 150 arcsec of the **TOI position** with a 30 arcsec margin for proper motion, then identify the target by its Gaia `source_id` (exact identity) instead of "nearest within 3 arcsec". Same JSON layout as `sky.py` plus a `target_source_id` set from the CSV.
3. Resumable (skip files that exist), 3-4 workers, a pause between requests, retries, a log. The ESA service answered in about 10 s per query on 2026-12-10; expect roughly 40-60 minutes in total. Never fake or fill a missing file.
4. Write `backend/app/ml/vet/neighbours_coverage.json`: how many labelled stars have neighbours, how many have a matched target.

## Acceptance
Coverage report shows at least 95% of the labelled stars with a neighbour file; the rest are listed. Re-running downloads nothing.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

