# 04 Does branch B (contamination) help?

Status: resolved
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

Ran all three pre-registered comparisons on the frozen folds with the existing
LightGBM configuration and all 2,524 labelled TICs represented in the cache.
Both augmented models pass the specified gate. Grouped delta ROC-AUC was
+0.012675 [0.005978, 0.019052] over TOI-only and
+0.013238 [0.007927, 0.018751] over full catalog. All time-forward point gains
were positive. Branch B alone had grouped ROC-AUC 0.746833 and time-forward
ROC-AUC 0.619313, 0.711487 and 0.703710.

The standalone audit found five exact Gaia IDs shared across different TICs,
with 6–10 affected test rows per grouped repeat and zero in the time-forward
tests. The negative class had a higher median neighbour count in this sample, and
Branch B includes target brightness. TFOP may also use neighbour evidence
when assigning dispositions. The result measures predictive value against
these dispositions. The frozen splits were retained.

See [the full results](../../../docs/ml/RESULTS.md) and
[`exp_contamination_report.json`](../../../backend/app/ml/vet/exp_contamination_report.json)
for the cutoff-specific intervals, the input hashes, and the descriptive audit.
Both original baseline AUCs were reproduced on every protocol. The repeat run
produced identical metrics and intervals, and all 28 existing vetting tests passed.

## Comments

- 2026-12-11, before fitting: use the five fixed feature sets and the existing
  `LGBM_PARAMS` with no hyperparameter search. Compare the branch-alone model
  to a constant probability of 0.5 as its chance reference. For each augmented
  model, require a grouped paired interval wholly above zero and a nonnegative
  point gain at each time-forward cutoff. Use the Ticket 02 features as defined,
  with one cached field per TIC and no cache provenance or identifier as a
  model feature.

