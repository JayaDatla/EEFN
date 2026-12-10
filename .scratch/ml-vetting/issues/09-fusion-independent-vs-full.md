# 09 Fusion: independent model vs full model

Status: open
Type: task
Blocked by: 04, 08
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
The core scientific test. Train two models on identical splits and compare them.

## Files
`backend/app/ml/vet/fusion.py`, `backend/validation/ml/train_fusion.py`, report `backend/app/ml/vet/fusion_report.json`, artifacts `backend/app/ml/vet/fusion_independent.pkl` and `fusion_full.pkl`.

## Steps
1. Branch outputs are **out-of-fold** predictions (nested, so no branch sees a test fold's labels). Stack with a regularised meta-learner (logistic regression or small gradient boosting).
2. Model I = branches A + B. Model F = A + B + C (C = existing catalog LightGBM).
3. Compare I vs F vs the TOI-only baseline vs the existing catalog model with paired star-bootstrap, star-grouped and time-forward.
4. Ablate each branch (drop one at a time).

## Acceptance
A table of AUC, PR-AUC, Brier with CIs for every model and ablation, plus a written interpretation. If F beats I only because of C, say "this gain is probably label circularity". If I does not beat the TOI-only baseline, say so and recommend not shipping a score.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

