# 02 Contamination features from the cached Gaia neighbours

Status: resolved
Type: task
Blocked by: 01
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Pure, tested functions that turn a target's Gaia neighbour list into contamination features (branch B).

## Files
- `backend/app/ml/vet/contamination.py`
- `backend/tests/test_vet_contamination.py`

## Input format
`backend/data/sky_cache/<tic>/neighbours.json` as described in spec.md section 2 (written by `backend/app/science/sky.py`). Use a hand-made dict in tests, not the cache.

## Features (for radius r in {21, 42, 63} arcsec = 1, 2 and 3 TESS pixels)
Let G_t be the target's G magnitude (the source with `is_target` true) and neighbours exclude the target.
- `n_neigh_r`: neighbours within r arcsec (G < 19).
- `contam_ratio_r`: sum over neighbours of 10^(-0.4 (G_i - G_t)). This is a flux ratio with no PSF weighting; say so in the docstring.
- `min_dG_r`: smallest G_i - G_t within r (NaN if none).
- `nearest_sep`: separation of the nearest neighbour; `nearest_bright_sep`: nearest with G_i - G_t <= 2.5.
- `target_G`; `has_target_match` (0/1).

## Rules
- If the target was not matched (`target_source_id` is None), every magnitude-based feature is **NaN, not 0**. "Could not check" must never look like "clean". Counts may still be computed from positions and are flagged by `has_target_match` = 0.
- Gaia positions are epoch J2016.0 and the TESS aperture is not a circle; note both as caveats in the module docstring. Do not try to correct them in this ticket.
- Pure functions, no I/O inside the feature function (a separate loader reads the JSON).

## Acceptance
Tests cover: no neighbours, one equal-brightness neighbour (ratio 1.0), a faint neighbour (small ratio), unmatched target -> NaN, boundary at exactly r, ordering invariance. Runs without the cache.

## Answer

Implemented the pure feature function and separate local JSON loader in
[`contamination.py`](../../../backend/app/ml/vet/contamination.py).
It uses inclusive 21, 42 and 63 arcsec radii and a strict G < 19 neighbour
cutoff. An unmatched target retains position-based counts and nearest
separation, while target-relative magnitude features are NaN.

All nine hand-made-payload tests and all 11 Ticket 01 tests passed on Python 3.13.
A read-only check processed all 512 cached fields and checked the per-radius
counts and flux ratios. The cache had 491 matched targets and 21 unmatched
targets. It also contained 1,396 rows at G ≥ 19 across 44 fields, which the
feature function excludes. No cache files were written and no model was fitted
on these features. This ticket required no experiment report.

## Comments

