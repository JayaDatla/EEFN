# 06 Retrain the light-curve branch on the larger Kepler set

Status: resolved
Type: task
Blocked by: 05
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Rebuild branch A on the larger data and measure it honestly, including by transit duration.

## Files
`backend/validation/ml/train_lc_branch.py`; model and report under `backend/app/ml/vet/` as new files (`lc_branch_v2.pkl`, `lc_branch_v2_report.json`). Do **not** overwrite `lightcurve_vetter.pkl`.

## Steps
1. Compute features with the existing `lightcurve_features.build_feature_vector` (import; do not edit) so training and serving cannot drift.
2. Gradient boosting with star-grouped CV x 10 repeats. Compare with the old model's numbers (82.9% +/- 5.6, macro-F1 0.81).
3. Report accuracy by duration bin (under 2 h, 2-4 h, over 4 h) with Wilson 95% intervals, as `duration_diagnostic.py` does.
4. **CNN gate**: only try a 1D CNN on folded views if the gradient-boosting model has clearly plateaued **and** you have at least about 3,000 labelled stars. If tried, it must beat the gradient-boosting model's star-grouped CV with a paired CI excluding zero, otherwise do not ship it. Document either outcome.

## Acceptance
Report with the numbers above. If accuracy is lower than the old model, say so and keep the old one.

## Answer

Rebuilt the shared features from the cached real light curves, reproduced the
Ticket 05 feature matrix, and ran all 50 KIC-disjoint folds. On 1,380 KOIs
from 1,184 KICs, v2 reached 85.77% mean fold accuracy (1.68 pp SD) and
0.8382 macro-F1. The historical reports give 82.92% (5.64 pp SD) and 0.8072
on 205 KOIs from 169 KICs.

| Duration | v2 accuracy [Wilson 95% CI] | Historical accuracy [Wilson 95% CI] |
|---|---:|---:|
| Under 2 h | 83.6% [78.2%, 87.9%], n=220 | 77.8% [54.8%, 91.0%], n=18 |
| 2–4 h | 86.9% [83.7%, 89.6%], n=497 | 91.0% [83.8%, 95.2%], n=100 |
| Over 4 h | 86.1% [83.3%, 88.5%], n=663 | 78.2% [68.4%, 85.6%], n=87 |

The 2–4 h accuracy point estimate was lower. Under 2 h, planet recall was
67/81 (82.7%) versus 9/10 (90.0%) in the historical report. The different
Kepler cohorts permit descriptive comparisons. All 48 relevant offline tests
passed, and the existing serving class successfully loaded the candidate and
vetted a real cached Kepler curve.

The CNN gate was closed because the batch contained 1,184 labelled stars.
The shipped model remains active. The new
[`lc_branch_v2.pkl`](../../../backend/app/ml/vet/lc_branch_v2.pkl) is the
candidate artifact for later evaluation. See the
[report](../../../backend/app/ml/vet/lc_branch_v2_report.json) and
[results write-up](../../../docs/ml/RESULTS.md).

## Comments

- 2026-12-11, before fitting: reuse the old vetter's fixed LightGBM parameters
  and training-only missingness augmentation. Use 5 KIC-grouped folds and seeds
  0–9, with no parameter search. Report mean fold accuracy and macro-F1 as in
  the old training report. For the duration comparison, average out-of-fold
  probabilities from the first five repeats to match the old diagnostic.
  Treat the old saved metrics as historical benchmarks on a different cohort.
  The old study table and train-star list are absent from this checkout, so a
  paired old-versus-new comparison on independently held-out stars is unavailable.

