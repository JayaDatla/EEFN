# 11 Per-branch explanations

Status: open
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

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

