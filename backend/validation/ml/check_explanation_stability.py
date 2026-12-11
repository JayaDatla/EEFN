"""Compare TreeSHAP attribution ranks from two TIC-bootstrap refits."""

import hashlib
import pickle
import subprocess

import numpy as np
from scipy.stats import spearmanr

from benchmark import BACKEND, GROUPED, OUTPUT_DIR, sha256_lf
from fetch_kepler_large import atomic_json
from train_fusion import FusionData, fit_stack, verify_disjoint
from app.ml.vet.explain import attribution_matrix
from app.ml.vet.fusion import BRANCH_SETS, predict_fusion

REPORT = OUTPUT_DIR / "explanation_stability_report.json"
VARIANTS = {name: BRANCH_SETS[name] for name in ("independent", "full")}
BOOTSTRAP_SEEDS = (11, 29)


def sample_stars(stars, train, seed):
    unique = np.unique(stars[train])
    by_star = {tic: train[stars[train] == tic] for tic in unique}
    rng = np.random.default_rng(seed)
    return np.concatenate([by_star[tic] for tic in rng.choice(unique, len(unique), replace=True)])


def checked_attributions(artifact, features):
    baseline, score, keys, matrix = attribution_matrix(artifact, features)
    np.testing.assert_allclose(score, predict_fusion(artifact, features), atol=1e-10, rtol=0)
    error = float(np.max(np.abs(baseline + matrix.sum(axis=1) - score)))
    if error > 1e-10:
        raise ValueError("Contributions do not reconstruct the fusion score")
    return keys, matrix, error


def rank_summary(a, b):
    correlation = [
        float(spearmanr(x, y).statistic) for x, y in zip(a, b, strict=True)
        if np.ptp(x) > 0 and np.ptp(y) > 0
    ]
    if not correlation:
        raise ValueError("No nonconstant attribution rankings")
    def top_five(row):
        return set(np.argsort(-row, kind="stable")[:5])

    overlap = [len(top_five(x) & top_five(y)) for x, y in zip(a, b, strict=True)]
    return {
        "n_rows": len(a), "n_valid_spearman": len(correlation),
        "median_spearman_rho": float(np.median(correlation)),
        "mean_spearman_rho": float(np.mean(correlation)),
        "spearman_rho_quartiles": np.percentile(correlation, [25, 50, 75]).tolist(),
        "mean_top_5_shared_features": float(np.mean(overlap)),
        "median_top_5_shared_features": float(np.median(overlap)),
    }


def main():
    data = FusionData()
    seed, train, test = next(data.splits(GROUPED))
    features = {name: values[test] for name, values in data.X.items()}
    matrices = {name: [] for name in VARIANTS}
    training = []
    for bootstrap_seed in BOOTSTRAP_SEEDS:
        sample = sample_stars(data.stars, train, bootstrap_seed)
        verify_disjoint(data.stars, sample, test)
        models, metas = fit_stack(data, sample, bootstrap_seed, VARIANTS)
        training.append({"seed": bootstrap_seed, "n_train": len(sample),
                         "n_unique_train_tics": len(np.unique(data.stars[sample]))})
        for name, branches in VARIANTS.items():
            artifact = {"branches": branches, "branch_models": models, "meta": metas[name],
                        "feature_columns": data.columns}
            matrices[name].append(checked_attributions(artifact, features))

    results = {}
    for name, ((keys_a, a, err_a), (keys_b, b, err_b)) in matrices.items():
        if keys_a != keys_b:
            raise ValueError("Bootstrap refits produced incompatible attribution keys")
        path = OUTPUT_DIR / f"fusion_{name}.pkl"
        saved_bytes = path.read_bytes()
        saved_keys, _, saved_error = checked_attributions(pickle.loads(saved_bytes), features)
        if saved_keys != keys_a:
            raise ValueError("Saved fusion artifact has a different attribution schema")
        results[name] = {
            **rank_summary(np.abs(a), np.abs(b)),
            "max_additivity_error_bootstrap": max(err_a, err_b),
            "max_additivity_error_saved_artifact": saved_error,
            "artifact_sha256": hashlib.sha256(saved_bytes).hexdigest(),
        }
        print(name, results[name], flush=True)
    report = {
        **data.provenance,
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True).strip(),
        "script_sha256": sha256_lf(__file__),
        "seed": {"outer": seed, "bootstrap": list(BOOTSTRAP_SEEDS)},
        "frozen_outer_fold": 0, "resampling_unit": "TIC",
        "n_outer_train": len(train), "n_train": training, "n_test": len(test),
        "n_test_tics": len(np.unique(data.stars[test])),
        "rank_method": "Per-TOI Spearman rho on absolute probability-unit attributions, with tied ranks averaged.",
        "limits": "One outer fold and two bootstrap refits measure repeatability under this perturbation. "
                  "Attributions describe model associations and catalog evidence can overlap with human labelling.",
        "models": results,
    }
    atomic_json(REPORT, report)


if __name__ == "__main__":
    main()
