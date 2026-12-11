# 11 Per-branch explanations

Status: resolved
Type: task
Blocked by: 10
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
A reader should see which evidence drove a score.

## Files
`backend/app/ml/vet/explain.py` and tests. Use TreeSHAP (the repo already serves SHAP-style contributions in `backend/app/ml/predict.py`; read it, do not edit it).

## Steps
1. Per-prediction top features and per-branch contribution shares (A, B, C).
2. Stability check: the same row explained under two bootstrap-trained models gives similar top features (report the rank correlation).
3. Document what an explanation does **not** mean (association, not causation; C-branch contributions reflect human labelling habits).

## Acceptance
Tests on a toy model; the stability number reported.

## Answer

Both artifacts support signed TreeSHAP-derived feature contributions and A/B/C
absolute shares. The saved scores reconstruct to floating-point precision.
Across 452 held-out TOIs, median Spearman rho was 0.586 for light curve + Gaia
and 0.641 for full fusion. The two refits shared an average 2.94 and 3.03
top-five features, respectively. This is partial agreement under two refits.
The explanation describes model associations, including catalog evidence
that may overlap with the human labelling process.
[Stability report](../../../backend/app/ml/vet/explanation_stability_report.json)

## Comments

- Before fitting, fix the first frozen grouped fold for the stability
  check. Draw two training bootstrap samples by TIC with replacement.
  Refit all branches and both logistic stacks for each sample. On each
  held-out TOI, compare the ranks of absolute attributions over all
  branch-qualified features, using Spearman correlation with average
  ranks for ties. Also report the overlap of the top five features.

