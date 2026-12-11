"""Ticket 06: retrain the light-curve branch on the verified Kepler batch."""

import hashlib
import json
import pickle
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import lightgbm as lgb
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedGroupKFold

from benchmark import BACKEND, BOOTSTRAP_RESAMPLES, OUTPUT_DIR, prediction_metrics, sha256_lf
from fetch_kepler_large import ROOT, validate_star

from app.ml.lightcurve_features import CLASS_NAMES, FEATURE_NAMES
from duration_diagnostic import BINS, wilson
from train_lightcurve_vetter import PARAMS, STELLAR_GROUP, _mask, augment_missingness

MODEL_VERSION = "lightcurve-vetter-gbm-2.0.0"
MODEL_PATH = OUTPUT_DIR / "lc_branch_v2.pkl"
REPORT_PATH = OUTPUT_DIR / "lc_branch_v2_report.json"
OLD_REPORT_PATH = BACKEND / "app" / "ml" / "lightcurve_vetter_report.json"
OLD_DURATION_PATH = BACKEND / "app" / "ml" / "duration_diagnostic_report.json"
SEEDS = tuple(range(10))
DURATION_REPEATS = 5
N_CLASSES = len(CLASS_NAMES)
PLANET = CLASS_NAMES.index("Planet Transit")


def load_and_rebuild():
    """Use the same featurizer as serving, and verify it reproduces Ticket 05's rows."""
    metadata_path = ROOT / "kepler_large_metadata.json"
    training_path = ROOT / "kepler_large_training_set.npz"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    groups_to_rows = defaultdict(list)
    for row in metadata["kois"]:
        groups_to_rows[row["kepid"]].append(row)

    rebuilt = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for index, (usable, rejected, _) in enumerate(
            pool.map(validate_star, groups_to_rows, groups_to_rows.values()), start=1
        ):
            if rejected:
                raise ValueError(f"Ticket 05 KOIs failed shared feature checks: {rejected}")
            rebuilt.extend((row, features) for row, features, _, _ in usable)
            if index % 300 == 0:
                print(f"Rebuilt features for {index}/{len(groups_to_rows)} KIC groups", flush=True)
    rebuilt.sort(key=lambda item: item[0]["kepoi_name"])
    rows, columns = zip(*rebuilt)
    X = np.stack(columns)
    y = np.array([row["label"] for row in rows])
    groups = np.array([row["kepid"] for row in rows])
    with np.load(training_path, allow_pickle=False) as saved:
        if saved["feature_names"].tolist() != FEATURE_NAMES:
            raise ValueError("Ticket 05 feature order differs from the serving schema")
        np.testing.assert_array_equal(saved["koi"], [row["kepoi_name"] for row in rows])
        np.testing.assert_array_equal(saved["labels"], y)
        np.testing.assert_array_equal(saved["groups"], groups)
        np.testing.assert_allclose(saved["features"], X, rtol=1e-12, atol=1e-12, equal_nan=True)

    hashes = {
        "ticket_05_training_sha256": hashlib.sha256(training_path.read_bytes()).hexdigest(),
        "ticket_05_metadata_sha256": sha256_lf(metadata_path),
        "shared_featurizer_sha256": sha256_lf(BACKEND / "app" / "ml" / "lightcurve_features.py"),
    }
    return X, y, groups, hashes


def fit(X, y, seed):
    augmented_x, augmented_y = augment_missingness(X, y)
    return lgb.LGBMClassifier(**PARAMS, random_state=seed, n_jobs=4).fit(augmented_x, augmented_y)


def cross_validate(X, y, groups):
    oof = np.full((len(SEEDS), len(y), N_CLASSES), np.nan)
    folds = []
    for i, seed in enumerate(SEEDS):
        splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
        for tr, te in splitter.split(X, y, groups):
            if np.intersect1d(groups[tr], groups[te]).size:
                raise ValueError("KIC overlap between train and test")
            if np.isfinite(oof[i, te]).any():
                raise ValueError("A KOI was scored twice in one repeat")
            model = fit(X[tr], y[tr], seed)
            p = model.predict_proba(X[te])
            oof[i, te] = p
            folds.append({
                "seed": seed, "n_train": len(tr), "n_test": len(te),
                "n_train_stars": len(np.unique(groups[tr])), "n_test_stars": len(np.unique(groups[te])),
                "accuracy": accuracy_score(y[te], p.argmax(axis=1)),
                "macro_f1": f1_score(y[te], p.argmax(axis=1), average="macro"),
                "masked_stellar_accuracy": accuracy_score(y[te], model.predict(_mask(X[te], STELLAR_GROUP))),
            })
        print(f"Finished grouped CV repeat {i + 1}/{len(SEEDS)}", flush=True)
    if not np.isfinite(oof).all():
        raise ValueError("Grouped evaluation did not produce a probability vector for every KOI")
    return oof, folds


def star_bootstrap_summary(y, pred, groups):
    """Bootstrap absolute pooled metrics by KIC for the new cohort."""
    stars, inverse = np.unique(groups, return_inverse=True)
    per_star = np.zeros((len(stars), N_CLASSES, N_CLASSES), dtype=int)
    np.add.at(per_star, (inverse, y, pred), 1)
    rng = np.random.default_rng(0)
    draws = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        sampled = rng.integers(len(stars), size=len(stars))
        cm = per_star[sampled].sum(axis=0)
        correct = cm.diagonal()
        support = cm.sum(axis=0) + cm.sum(axis=1)
        per_class_f1 = np.divide(2 * correct, support, out=np.zeros(N_CLASSES), where=support > 0)
        draws.append((correct.sum() / cm.sum(), per_class_f1.mean()))
    intervals = np.percentile(draws, [2.5, 97.5], axis=0).T
    return {"accuracy_ci95": intervals[0].tolist(), "macro_f1_ci95": intervals[1].tolist(),
            "resamples": BOOTSTRAP_RESAMPLES, "seed": 0}


def by_duration(duration, y, pred):
    correct = y == pred
    results = []
    for name, lo, hi in BINS:
        mask = (duration >= lo) & (duration < hi) & np.isfinite(duration)
        planet = mask & (y == PLANET)
        n, k = int(mask.sum()), int(correct[mask].sum())
        n_planet, k_planet = int(planet.sum()), int(correct[planet].sum())
        results.append({
            "duration_bin": name, "n": n, "n_correct": k,
            "accuracy": k / n if n else None, "accuracy_ci95": wilson(k, n),
            "n_true_planets": n_planet, "n_correct_planets": k_planet,
            "planet_recall": k_planet / n_planet if n_planet else None,
            "planet_recall_ci95": wilson(k_planet, n_planet),
            "class_counts": {name: int((mask & (y == i)).sum()) for i, name in enumerate(CLASS_NAMES)},
        })
    if sum(row["n"] for row in results) != len(y):
        raise ValueError("Duration bins don't cover every scored KOI")
    return results


def build_report(X, y, groups, oof, folds, hashes):
    old = json.loads(OLD_REPORT_PATH.read_text(encoding="utf-8"))
    old_duration = json.loads(OLD_DURATION_PATH.read_text(encoding="utf-8"))
    mean_oof = oof.mean(axis=0)
    pred = mean_oof.argmax(axis=1)
    five_repeat_pred = oof[:DURATION_REPEATS].mean(axis=0).argmax(axis=1)
    duration = X[:, FEATURE_NAMES.index("duration_h")]
    cv_accuracy = float(np.mean([fold["accuracy"] for fold in folds]))
    cv_f1 = float(np.mean([fold["macro_f1"] for fold in folds]))
    majority = float(np.bincount(y).max() / len(y))
    return {
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True).strip(),
        "script_sha256": sha256_lf(__file__),
        **hashes,
        "model_version": MODEL_VERSION, "device": "cpu",
        "versions": {"python": sys.version.split()[0], "lightgbm": lgb.__version__,
                     "scikit_learn": sklearn.__version__, "numpy": np.__version__},
        "seed": list(SEEDS), "final_seed": 0, "n_train": [fold["n_train"] for fold in folds], "n_test": len(y),
        "n_kois": len(y), "n_stars": len(np.unique(groups)),
        "class_counts": {name: int((y == i).sum()) for i, name in enumerate(CLASS_NAMES)},
        "protocol": "5 stratified KIC-grouped folds, 10 repeats; unweighted headline means over 50 held-out folds",
        "lightgbm_params": PARAMS, "hyperparameter_search": "none",
        "feature_names": FEATURE_NAMES, "missingness_augmentation": "Old vetter augmentation on training folds only",
        "optional_features_entirely_missing": [name for i, name in enumerate(FEATURE_NAMES) if np.isnan(X[:, i]).all()],
        "cv_accuracy_mean": cv_accuracy,
        "cv_accuracy_std": float(np.std([fold["accuracy"] for fold in folds])),
        "cv_macro_f1_mean": cv_f1,
        "cv_accuracy_with_stellar_inputs_missing": float(np.mean([fold["masked_stellar_accuracy"] for fold in folds])),
        "majority_class_baseline": majority,
        "folds": folds,
        "pooled_oof": {
            "accuracy": accuracy_score(y, pred), "macro_f1": f1_score(y, pred, average="macro"),
            "multiclass_brier": float(np.mean(np.sum((mean_oof - np.eye(N_CLASSES)[y]) ** 2, axis=1))),
            "confusion_matrix": confusion_matrix(y, pred, labels=range(N_CLASSES)).tolist(),
            "star_bootstrap": star_bootstrap_summary(y, pred, groups),
            "planet_vs_rest_metrics": prediction_metrics(pd.DataFrame({
                "label": (y == PLANET).astype(int), "probability": mean_oof[:, PLANET],
            })),
        },
        "duration_protocol": "Mean out-of-fold probabilities from seeds 0–4; historical bin boundaries; Wilson intervals over KOIs",
        "duration_overall_accuracy": accuracy_score(y, five_repeat_pred),
        "by_duration": by_duration(duration, y, five_repeat_pred),
        "historical_comparison": {
            "n_kois": old["n_kois"], "n_stars": old["n_stars"], "model_version": old["model_version"],
            "cv_accuracy_mean": old["cv_accuracy_mean"], "cv_accuracy_std": old["cv_accuracy_std"],
            "cv_macro_f1_mean": old["cv_macro_f1_mean"], "duration_overall_accuracy": old_duration["overall_accuracy"],
            "by_duration": old_duration["by_duration"],
            "accuracy_point_difference": cv_accuracy - old["cv_accuracy_mean"],
            "macro_f1_point_difference": cv_f1 - old["cv_macro_f1_mean"],
            "comparison_type": "Different Kepler cohorts; no paired old-vs-new effect estimate",
        },
        "cnn_gate": {"n_labelled_stars": len(np.unique(groups)), "approximate_minimum": 3000, "tried": False},
        "caveats": [
            "The old training KICs and its study table are unavailable for a matched holdout comparison.",
            "The larger cohort differs in selection and class proportions and has no cross-matched photometry.",
            "Wilson intervals treat KOI outcomes within each bin as independent; some KOIs share a KIC.",
            "The historical duration bins put exactly 4 h in the last bin for compatibility; no new KOI is exactly 4 h.",
            "This measures Kepler long-cadence label prediction. TESS transfer is a later ticket.",
        ],
    }


def main():
    X, y, groups, hashes = load_and_rebuild()
    oof, folds = cross_validate(X, y, groups)
    report = build_report(X, y, groups, oof, folds, hashes)
    trained_at = datetime.now(timezone.utc).isoformat()
    model = fit(X, y, seed=0)
    artifact = {
        "model": model, "model_version": MODEL_VERSION, "trained_at": trained_at,
        "feature_names": FEATURE_NAMES, "class_names": CLASS_NAMES,
        "n_kois": len(y), "n_stars": report["n_stars"],
        "lightgbm_version": lgb.__version__, "sklearn_version": sklearn.__version__,
        **hashes,
    }
    with MODEL_PATH.open("wb") as file:
        pickle.dump(artifact, file)
    report["trained_at"] = trained_at
    report["artifact_sha256"] = hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()
    report["production_action"] = "Keep the shipped vetter in place; v2 remains a Kepler-trained candidate."
    REPORT_PATH.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"CV accuracy {report['cv_accuracy_mean']:.6f} (fold SD {report['cv_accuracy_std']:.6f}); "
          f"macro-F1 {report['cv_macro_f1_mean']:.6f}")
    for bucket in report["by_duration"]:
        print(bucket)
    print(f"Wrote {MODEL_PATH} and {REPORT_PATH}")


if __name__ == "__main__":
    main()
