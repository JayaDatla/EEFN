# 09 Fusion: independent model vs full model

Status: resolved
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

All four frozen protocols ran with nested TIC-grouped stacking. Full minus
independent ROC-AUC was +0.0653 [0.0549, 0.0769] in grouped CV and
+0.1076 [0.0827, 0.1335], +0.1328 [0.0946, 0.1725] and
+0.1567 [0.0899, 0.2278] for the forward cutoffs.
The independent stack trailed TOI-only everywhere. The full stack beat the
catalog reference in grouped CV and trailed its point estimate at all forward
cutoffs. TFOP's use of catalog evidence probably explains part of the gain
over A+B through label circularity. These results do not support shipping a
score. The two artifacts are experimental.
[Results tables](../../../docs/ml/RESULTS.md) · [Fusion report](../../../backend/app/ml/vet/fusion_report.json)

## Comments

- Before fitting, reuse Ticket 08's covered cohort, Gaia-alias and Kepler
  exclusions, and sector release cutoff. Fit gradient boosting with the fixed
  existing settings. Fit an L2 logistic stack on three grouped inner folds
  inside each frozen outer training fold. No hyperparameter search. Compare
  both stacks, all drop-one variants and the two matched tabular references.

