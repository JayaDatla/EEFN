# 01 Benchmark harness and frozen splits

Status: open
Type: task
Blocked by: none
Gate: none
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
One place that defines the splits, metrics and comparison method every later ticket uses, and proves it
reproduces the published baselines. Nothing else in the plan is trustworthy without this.

## Files to create (allowed paths only)
- `backend/validation/ml/benchmark.py`: loads `validation/data/validation_dataset.csv`, keeps CP/KP/FP/FA, label CP/KP=1 FP/FA=0.
- `backend/app/ml/vet/splits.json`: frozen splits (row index lists) for star-grouped 5-fold seeds 0-9 (`StratifiedGroupKFold`, group `tid`) and for the cutoffs 2020-12-31, 2021-12-31, 2022-12-31 (train: `toi_created` <= cutoff; test: later TOIs whose stars are not in train, as `honest_evaluation.py` does). Include a sha256 of the dataset file and of the splits.
- `backend/app/ml/vet/benchmark_report.json`: baseline numbers.
- `backend/tests/test_vet_benchmark.py`: tests below.

## Steps
1. Read `backend/validation/scripts/honest_evaluation.py` and reuse its functions by import (`TOI_ONLY`, `TIME_CUTOFFS`, `metrics`, `star_bootstrap`, `oof_predictions`). Do not copy-edit that file.
2. Build the splits once, save them, and make `benchmark.py` load them (never recompute).
3. Implement `evaluate(model_factory, feature_columns, protocol)` returning AUC, PR-AUC, Brier, ECE (10 bins), accuracy@0.5, grade-band FP rates, and `compare(a_preds, b_preds)` giving the paired star-bootstrap (2,000 resamples) 95% CI on delta-AUC.
4. Reproduce the baselines: the TOI-table-only LightGBM and the full catalog LightGBM (`LGBM_PARAMS`, `build_features` from `validation/scripts/train_and_serialize_model.py`).
5. Add a shuffled-label sanity check (AUC about 0.5) and a check that no forbidden column (`tfopwg_disp`, `rowupdate`, `release_date`, `toi_created`) is in any feature list.

## Acceptance
- Star-grouped AUC for the full model is 0.926 +/- 0.003 and the TOI-only baseline 0.919 +/- 0.003; time-forward AUCs 0.844, 0.869, 0.875 each +/- 0.005. If you cannot reproduce them, **stop** and write why in Comments; do not proceed.
- `splits.json` is committed and its hash is in the report.
- Tests (no network): splits are disjoint by star within each fold, label mapping is correct (1,323 positive / 1,344 negative), forbidden columns rejected, shuffled-label AUC in [0.45, 0.55] (skip if the dataset file is absent).

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

