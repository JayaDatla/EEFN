# 10 Calibration and an 'unsure' band

Status: open
Type: task
Blocked by: 09
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Probabilities that mean what they say, and a way to decline to answer.

## Files
`backend/app/ml/vet/calibration.py`, `backend/validation/ml/calibrate.py`, report `backend/app/ml/vet/calibration_report.json`.

## Steps
1. Isotonic (and sigmoid for comparison) calibration fitted on out-of-fold predictions only; evaluate on held-out folds and forward in time. Reliability diagram data (10 bins), Brier, ECE.
2. Abstention: either a score band (for example 0.35-0.65) or split-conformal prediction with a stated coverage. Report the share abstained and the accuracy on the answered part.
3. Report the grade-band false-positive rates (A >= 0.90, B >= 0.75, C >= 0.50, D >= 0.25, F below) for the independent and full models, honestly including time-forward.

## Acceptance
Calibration does not get worse than the uncalibrated model forward in time; the abstention trade-off is a table, not a single number.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

