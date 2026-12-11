# 08 TESS fine-tune and time-forward evaluation of branch A

Status: resolved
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

Branch A alone fell below the matched TOI-only reference in all four
protocols, overall and under two hours. In grouped CV on 2,268 TOIs, the
TOI-only, direct Kepler transfer, TESS-only and Kepler-to-TESS ROC-AUCs were
0.9143, 0.7371, 0.8439 and 0.8297, respectively. On the 660 TOIs under two
hours they were 0.9275, 0.6755, 0.7936 and 0.7770.

Kepler pretraining with continued boosting improved the time-forward point
estimates relative to TESS-only, while still trailing TOI-only. Native
cadence changed the grouped short-duration AUC by −0.0024
(paired 95% CI [−0.0220, +0.0172]). All three native-cadence short-duration
time-forward intervals also spanned zero.

The new-cohort evaluation uses the frozen TIC folds and restricts historical
training to selected sectors that were public by the cutoff. Selected sectors,
ephemerides and labels come from retrospective archive snapshots. See the
[full report](../../../backend/app/ml/vet/lc_branch_tess_report.json) for
duration and observed-transit breakdowns, paired intervals and calibration,
and the [results write-up](../../../docs/ml/RESULTS.md) for the comparison.

## Comments

- 2026-12-11 planned protocol before scoring. Use Ticket 01 indices and seeds
  unchanged. Evaluate only TOIs with measured transit depth and finite shared
  folded views, then restrict training within each time-forward fold to selected
  sectors acquired and publicly released by its cutoff. Fit the TOI-only
  reference on the identical rows. Exclude all TICs sharing a verified Gaia
  identity and all TICs within 5 arcsec of a Ticket 05 Kepler target.
- Use the Ticket 06 planet probability as the direct Kepler transfer.
  Withhold stellar and colour features to keep the comparison on Branch A.
  Use fixed LightGBM parameters for TESS-only fitting. For continued boosting,
  map Kepler classes to planet versus other, pretrain 150 rounds and continue
  for 150 rounds using only the current TESS training fold. This aligns with
  the 300-round TESS-only model. No hyperparameter search or calibration fit.
- For the separate native-cadence comparison, fit matched TESS-only models
  with and without rebinning on the intersection of usable rows. Count observed
  events from quality-filtered native cadences inside the predicted transit
  window. Compare against TOI-only overall and under two hours with 2,000
  paired TIC-bootstrap draws. Keep the frozen partitions for both analyses.

