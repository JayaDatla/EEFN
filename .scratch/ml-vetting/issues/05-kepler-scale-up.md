# 05 Scale up the Kepler training set

Status: open
Type: task
Blocked by: 01
Gate: HUMAN APPROVAL (large download, size to be estimated first)
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
The light-curve branch was trained on 205 KOIs. Several thousand labelled KOIs exist. More data is the most credible way to improve branch A.

## Before running: estimate and get approval
Count the labelled KOIs (confirmed + false positive) in the NASA Exoplanet Archive cumulative table, estimate bytes per star by downloading 5 stars and measuring, extrapolate, and write the estimate and disk needed in Comments. Wait for `APPROVED by <name> <date>`.

## Files
`backend/validation/ml/fetch_kepler_large.py` (read `backend/validation/scripts/fetch_real_kepler_dataset.py` first and **import from it, do not edit it**). Output under `backend/data/ml/kepler_large/` (gitignored). Never overwrite `backend/validation/data/real_kepler_training_set.npz` or the existing cache.

## Steps
1. Select KOIs with a clear label: CONFIRMED or FALSE POSITIVE, with the same class mapping used by the existing set (Planet Transit / Eclipsing Binary / Not Transit-Like from the false-positive flags). Record the mapping in a JSON next to the data.
2. Keep star ids (`kepid`) so the CV is grouped by star.
3. Resumable, polite, logged; record failures; never substitute synthetic data for a missing light curve.
4. Write `kepler_large_metadata.json` (counts per class, per duration bin: under 2 h, 2-4 h, over 4 h, because short transits were under-represented: 18 of 205).

## Acceptance
Counts reported; at least 1,000 labelled KOIs or a written explanation why not; short-transit (under 2 h) count reported.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

