# 06 Retrain the light-curve branch on the larger Kepler set

Status: open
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

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

