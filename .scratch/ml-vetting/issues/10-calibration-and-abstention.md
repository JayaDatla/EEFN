# 10 Calibration and an 'unsure' band

Status: resolved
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

Completed the evaluation on all four frozen protocols using TIC-disjoint
calibration scores. Sigmoid cleared the Brier and ECE forward gate for A+B.
No calibrator cleared it for A+B+C. At the 2020 cutoff, full-stack sigmoid
Brier fell from 0.1971 to 0.1963, while ECE increased from 0.0656 to 0.0677.
The raw full stack remains the reference. The score remains experimental.

In grouped CV the 0.35–0.65 band abstained on 22.4% of A+B sigmoid cases
with 85.6% accuracy among answers, and 11.9% of full raw cases with 90.9%
accuracy among answers. For A+B in the 2022 test, this band reduced answered
accuracy from 75.3% to 73.1%. The reports give the trade-offs at four bands,
with bin counts, reliability, Brier, ECE and grade-band false-positive
fractions. All 42 relevant offline tests passed.
[Results tables](../../../docs/ml/RESULTS.md) · [Calibration report](../../../backend/app/ml/vet/calibration_report.json)

## Comments

- Before fitting, use a grouped training-side holdout to generate out-of-fold
  calibration scores. For time-forward tests, reserve the latest roughly 20%
  of outer training TICs and drop early siblings from the stack fit. Compare
  isotonic and sigmoid against that same raw stack using 10-bin ECE and Brier.
  Require both metrics to be no worse at every forward cutoff. Evaluate fixed
  symmetric score bands so outer results cannot tune the abstention threshold.

