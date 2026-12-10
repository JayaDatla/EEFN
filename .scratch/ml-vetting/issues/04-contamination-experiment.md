# 04 Does branch B (contamination) help?

Status: open
Type: task
Blocked by: 02, 03
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Answer one question with the frozen protocol: do the contamination features improve prediction beyond the TOI table, and beyond the full catalog model?

## Files
`backend/validation/ml/exp_contamination.py`; results to `backend/app/ml/vet/exp_contamination_report.json`; a short section in `docs/ml/RESULTS.md`.

## Experiments (pre-registered; do not add others after seeing results)
1. TOI-table-only baseline vs TOI-only + branch B features.
2. Full catalog model vs full + branch B features.
3. Branch B alone (a sanity check: it should be weak by itself; if it is strong, suspect leakage and investigate before continuing).
Use the splits from ticket 01 and the paired star-bootstrap. Hyperparameters fixed to `LGBM_PARAMS` (no tuning in this ticket).

## Acceptance
Report each delta-AUC with its 95% CI under star-grouped CV and each time-forward cutoff. State the verdict in plain words: accepted (lower bound above zero and not worse forward), or not accepted. **A negative result is a valid, useful outcome.** Note that TFOP also checks neighbours, so any gain is "partly independent" evidence.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

