"""Ticket 09 nested KIC/TIC-safe stacking on frozen TESS folds."""

import hashlib
import json
import pickle
import subprocess
from itertools import combinations

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from benchmark import BACKEND, BOOTSTRAP_RESAMPLES, OUTPUT_DIR, TOI_ONLY, Benchmark, compare
from benchmark import make_model, prediction_metrics, sha256_lf, validate_features
from eval_lc_on_tess import (
    BRANCH_COLUMNS, BRANCH_INDEX, COVERAGE, DEPTH_INDEX, KEPLER_ROOT, MANIFEST,
    binary_model, gaia_aliases, load_features, shared_kepler_stars, temporal_training_mask,
)
from exp_contamination import gaia_features
from fetch_kepler_large import atomic_json
from train_lightcurve_vetter import PARAMS
from app.ml.vet.fusion import BRANCH_SETS, branch_probabilities, fit_meta, predict_meta

REPORT = OUTPUT_DIR / "fusion_report.json"
MODELS = {name: branches for name, branches in BRANCH_SETS.items() if name != "drop_c"}
COMPARISONS = {
    "full_minus_independent": ("full", "independent"),
    "independent_minus_toi": ("independent", "toi_only"),
    "full_minus_toi": ("full", "toi_only"),
    "independent_minus_catalog": ("independent", "catalog"),
    "full_minus_catalog": ("full", "catalog"),
    "full_minus_drop_a": ("full", "drop_a"),
    "full_minus_drop_b": ("full", "drop_b"),
}


class FusionData:
    def __init__(self):
        self.bench = Benchmark()
        self.y = self.bench.y
        self.stars = self.bench.data["tid"].to_numpy()
        digest = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))
        self.records = manifest["records"]
        expected = [(i, int(r.tid), f"{r.toi:.2f}") for i, r in enumerate(self.bench.data.itertuples())]
        if (coverage["manifest_sha256"] != digest
                or manifest["dataset_sha256"] != self.bench.manifest["dataset_sha256"]
                or [(r["index"], r["tic"], r["toi"]) for r in self.records] != expected):
            raise ValueError("TESS cache and frozen benchmark rows differ")
        arrays, hashes = load_features(self.bench, self.records, digest)
        kepler = json.loads((KEPLER_ROOT / "kepler_large_metadata.json").read_text(encoding="utf-8"))
        sky_ok, _ = shared_kepler_stars(self.bench, kepler["kois"])
        alias_ok, _ = gaia_aliases(self.bench)
        self.usable = sky_ok & alias_ok & np.isfinite(arrays["coarse"][:, DEPTH_INDEX]) & (arrays["reasons"] == "")
        branch_b, cache = gaia_features(self.bench.data["tid"])
        self.columns = {"A": BRANCH_COLUMNS, "B": branch_b.columns.to_list(),
                        "C": self.bench.full_columns, "toi_only": TOI_ONLY}
        for names in self.columns.values():
            validate_features(names)
        self.X = {"A": arrays["coarse"][:, BRANCH_INDEX], "B": branch_b.to_numpy(),
                  "C": self.bench.features[self.columns["C"]].to_numpy(),
                  "toi_only": self.bench.features[TOI_ONLY].to_numpy()}
        self.provenance = {**hashes, "dataset_sha256": self.bench.manifest["dataset_sha256"],
                           "splits_sha256": self.bench.manifest["splits_sha256"], "gaia_cache": cache}

    def splits(self, protocol):
        available = temporal_training_mask(protocol, self.records) & self.usable
        for run in self.bench.protocols[protocol]:
            for fold in run["folds"]:
                train, test = np.array(fold["train"]), np.array(fold["test"])
                train, test = train[available[train]], test[self.usable[test]]
                verify_disjoint(self.stars, train, test)
                yield run["seed"], train, test


def verify_disjoint(stars, train, test):
    if not len(train) or not len(test) or np.intersect1d(stars[train], stars[test]).size:
        raise ValueError("Expected nonempty TIC-disjoint fitting and validation rows")


def branch_models(data, rows, seed, branches=("A", "B", "C")):
    return {
        name: (binary_model(seed, PARAMS["n_estimators"]) if name == "A" else make_model(seed))
        .fit(data.X[name][rows], data.y[rows])
        for name in branches
    }


def fit_stack(data, train, seed, variants):
    branches = tuple(sorted({branch for spec in variants.values() for branch in spec}))
    scores = {branch: np.full(len(train), np.nan) for branch in branches}
    folds = StratifiedGroupKFold(3, shuffle=True, random_state=seed)
    for fit, validation in folds.split(data.X["A"][train], data.y[train], data.stars[train]):
        verify_disjoint(data.stars, train[fit], train[validation])
        models = branch_models(data, train[fit], seed, branches)
        for name, p in branch_probabilities(models, data.X, train[validation]).items():
            scores[name][validation] = p
    if not all(np.isfinite(values).all() for values in scores.values()):
        raise ValueError("Incomplete inner out-of-fold predictions")
    metas = {name: fit_meta(scores, data.y[train], spec) for name, spec in variants.items()}
    return branch_models(data, train, seed, branches), metas


def score_stack(data, stack, test, variants):
    models, metas = stack
    probabilities = branch_probabilities(models, data.X, test)
    return {name: predict_meta(metas[name], probabilities, branches) for name, branches in variants.items()}


def pooled(data, records):
    totals, counts = {}, np.zeros(len(data.y), dtype=int)
    for rows, scores in records:
        counts[rows] += 1
        for name, p in scores.items():
            totals.setdefault(name, np.zeros(len(data.y)))[rows] += p
    rows = np.flatnonzero(counts)
    return {name: data.bench.predictions(rows, values[rows] / counts[rows], data.y)
            for name, values in totals.items()}


def absolute_intervals(predictions):
    first = next(iter(predictions.values()))
    y, stars = first["label"].to_numpy(), first["tid"].to_numpy()
    lookup = {tic: np.flatnonzero(stars == tic) for tic in np.unique(stars)}
    tics = np.array(list(lookup))
    scores = {key: value["probability"].to_numpy() for key, value in predictions.items()}
    draws = {key: [] for key in scores}
    rng = np.random.default_rng(0)
    for _ in range(BOOTSTRAP_RESAMPLES):
        rows = np.concatenate([lookup[tic] for tic in rng.choice(tics, len(tics), replace=True)])
        yy = y[rows]
        if np.unique(yy).size < 2:
            continue
        for key, p in scores.items():
            pp = p[rows]
            draws[key].append((roc_auc_score(yy, pp), average_precision_score(yy, pp), brier_score_loss(yy, pp)))
    return {key: dict(zip(("roc_auc", "pr_auc", "brier"),
                         np.percentile(samples, [2.5, 97.5], axis=0).T.tolist()))
            for key, samples in draws.items()}


def evaluate(data, protocol):
    records, folds = [], []
    for i, (seed, train, test) in enumerate(data.splits(protocol), 1):
        stack = fit_stack(data, train, seed, MODELS)
        scores = score_stack(data, stack, test, MODELS)
        scores["drop_c"] = scores["independent"]
        scores["catalog"] = stack[0]["C"].predict_proba(data.X["C"][test])[:, 1]
        base = make_model(seed).fit(data.X["toi_only"][train], data.y[train])
        scores["toi_only"] = base.predict_proba(data.X["toi_only"][test])[:, 1]
        records.append((test, scores))
        folds.append({"seed": seed, "n_train": len(train), "n_test": len(test)})
        if i % 5 == 0:
            print(f"{protocol}: fitted {i} outer folds", flush=True)
    predictions = pooled(data, records)
    point_metrics = {key: prediction_metrics(p) for key, p in predictions.items()}
    ci = absolute_intervals({key: p for key, p in predictions.items() if key != "drop_c"})
    ci["drop_c"] = ci["independent"]
    paired = {key: compare(predictions[a], predictions[b]) for key, (a, b) in COMPARISONS.items()}
    return {"folds": folds, "n_test": len(predictions["full"]), "metrics": point_metrics,
            "absolute_ci95": ci, "paired_auc_differences": paired}


def main():
    data = FusionData()
    report = {
        **data.provenance,
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True).strip(),
        "fusion_script_sha256": sha256_lf(__file__),
        "seed": {"grouped": list(range(10)), "forward": 42, "final": 0, "bootstrap": 0},
        "features": data.columns, "branches": BRANCH_SETS, "auc_comparisons": COMPARISONS,
        "ci_method": "2000 paired TIC bootstrap draws; PR-AUC is average precision",
        "scope": "Matched retrospective TESS cohort; training sectors must be public by each time cutoff.",
        "n_covered": int(data.usable.sum()), "protocols": {},
    }
    for protocol in data.bench.protocols:
        report["protocols"][protocol] = evaluate(data, protocol)
        print(protocol, {key: round(v["roc_auc"], 5)
                         for key, v in report["protocols"][protocol]["metrics"].items()}, flush=True)
        atomic_json(REPORT, report)
    variants = {key: MODELS[key] for key in ("independent", "full")}
    train = np.flatnonzero(data.usable)
    models, metas = fit_stack(data, train, 0, variants)
    for name, branches in variants.items():
        path = OUTPUT_DIR / f"fusion_{name}.pkl"
        artifact = {"name": name, "branches": branches, "meta": metas[name],
                    "branch_models": {branch: models[branch] for branch in branches},
                    "feature_columns": {branch: data.columns[branch] for branch in branches},
                    "splits_sha256": report["splits_sha256"]}
        with path.open("wb") as file:
            pickle.dump(artifact, file)
    report["artifacts"] = {name: hashlib.sha256((OUTPUT_DIR / f"fusion_{name}.pkl").read_bytes()).hexdigest()
                           for name in variants}
    atomic_json(REPORT, report)


if __name__ == "__main__":
    main()
