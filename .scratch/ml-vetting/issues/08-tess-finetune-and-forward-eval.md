# 08 TESS fine-tune and time-forward evaluation of branch A

Status: open
Type: task
Blocked by: 06, 07
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Measure branch A on TESS with the frozen splits.

## Files
`backend/validation/ml/eval_lc_on_tess.py`; report `backend/app/ml/vet/lc_branch_tess_report.json`.

## Steps
1. Features from TESS light curves with the same `build_feature_vector` (binned to the Kepler 29.4-minute cadence, as the existing code does). Also record results for the native 2-minute cadence if time allows, as a clearly separate experiment (a reviewer asked whether the 29.4-minute binning hurts short transits).
2. Evaluate (a) Kepler-trained model applied to TESS, (b) trained on TESS with star-grouped CV, (c) Kepler-pretrained then fine-tuned on TESS (fine-tune only inside the training fold). Use the ticket 01 splits, including the time-forward cutoffs.
3. Break results down by transit duration and by number of transits observed.

## Acceptance
Report plus a plain-words verdict: does branch A alone beat the TOI-only baseline, and on short transits? Note calibration separately (Kepler calibration does not carry over to TESS).

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

