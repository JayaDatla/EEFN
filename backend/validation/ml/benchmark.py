"""Ticket 01 benchmark on the committed, star-disjoint TOI splits.

Run this file with --freeze-splits for the initial freeze only. With no
arguments it loads the frozen splits and writes the baseline report.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedGroupKFold

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / "validation" / "scripts"))
sys.path.insert(0, str(BACKEND.parent / "validation" / "scripts"))

from honest_evaluation import (  # noqa: E402
    TIME_CUTOFFS,
    TOI_ONLY,
    make_model,
    metrics,
    oof_predictions,
    star_bootstrap,
)
from train_and_serialize_model import DATA_PATH, LGBM_PARAMS, build_features  # noqa: E402

OUTPUT_DIR = BACKEND / "app" / "ml" / "vet"
SPLITS_PATH = OUTPUT_DIR / "splits.json"
REPORT_PATH = OUTPUT_DIR / "benchmark_report.json"
LABELS = {"CP": 1, "KP": 1, "FP": 0, "FA": 0}
FORBIDDEN = {"label", "tfopwg_disp", "rowupdate", "release_date", "toi_created"}
GROUPED = "star_grouped_5fold"
FOLD_SEEDS = tuple(range(10))
TIME_MODEL_SEED = LGBM_PARAMS["random_state"]
SHUFFLE_SEED = 42
BOOTSTRAP_SEED = 0
BOOTSTRAP_RESAMPLES = 2000


def load_labelled_data(data_path=DATA_PATH):
    data = pd.read_csv(data_path)
    data = data.loc[data["tfopwg_disp"].isin(LABELS)].reset_index(drop=True)
    data["label"] = data["tfopwg_disp"].map(LABELS).astype(int)
    return data


def sha256_lf(path):
    """Hash the file's LF form so Git's CRLF checkout setting is immaterial."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def splits_digest(protocols):
    payload = json.dumps(protocols, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def time_protocol(cutoff):
    return f"time_forward_train_to_{cutoff}"


def freeze_splits(data_path=DATA_PATH, splits_path=SPLITS_PATH):
    """Generate the split indices once and refuse to overwrite a freeze."""
    data = load_labelled_data(data_path)
    stars, y = data["tid"].to_numpy(), data["label"].to_numpy()
    dates = pd.to_datetime(data["toi_created"], errors="coerce")
    protocols = {GROUPED: []}
    for seed in FOLD_SEEDS:
        splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
        folds = [{"train": tr.tolist(), "test": te.tolist()}
                 for tr, te in splitter.split(data, y, stars)]
        protocols[GROUPED].append({"seed": seed, "folds": folds})

    for cutoff in TIME_CUTOFFS:
        train = np.flatnonzero(dates <= cutoff)
        later = np.flatnonzero(dates > cutoff)
        test = later[~np.isin(stars[later], stars[train])]
        protocols[time_protocol(cutoff)] = [{
            "seed": TIME_MODEL_SEED,
            "folds": [{"train": train.tolist(), "test": test.tolist()}],
        }]

    manifest = {
        "schema_version": 1,
        "index_basis": "Zero-based rows after filtering CP/KP/FP/FA in CSV order",
        "dataset_sha256": sha256_lf(data_path),
        "dataset_hash_format": "SHA-256 of CSV bytes with CRLF normalized to LF",
        "splits_sha256": splits_digest(protocols),
        "protocols": protocols,
    }
    with Path(splits_path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, separators=(",", ":"))
        stream.write("\n")


def validate_features(columns):
    forbidden = FORBIDDEN.intersection(column.strip().lower() for column in columns)
    if forbidden:
        raise ValueError(f"Forbidden benchmark features: {', '.join(sorted(forbidden))}")


def prediction_metrics(predictions):
    y = predictions["label"].to_numpy()
    p = predictions["probability"].to_numpy()
    # Left-closed bins, with p=1 assigned to the last bin.
    ece_bins = np.minimum((p * 10).astype(int), 9)
    gaps = [abs(p[ece_bins == i].mean() - y[ece_bins == i].mean())
            * (ece_bins == i).mean() for i in np.unique(ece_bins)]
    grades = np.searchsorted([0.25, 0.50, 0.75, 0.90], p, side="right")
    grade_rates = {}
    for i, grade in enumerate("FDCBA"):
        in_grade = y[grades == i]
        grade_rates[grade] = {
            "n": int(len(in_grade)),
            "n_false_positive": int((in_grade == 0).sum()),
            "false_positive_rate": float((in_grade == 0).mean()) if len(in_grade) else None,
        }
    return {
        **metrics(y, p),
        "pr_auc": float(average_precision_score(y, p)),
        "ece_10": float(sum(gaps)),
        "grade_band_false_positive_rates": grade_rates,
    }


def compare(a_preds, b_preds):
    """Compare A minus B on identical test rows, paired by TIC star ID."""
    if not a_preds.index.is_unique or not b_preds.index.is_unique:
        raise ValueError("Expected one probability per test row")
    if len(a_preds) != len(b_preds) or not a_preds.index.isin(b_preds.index).all():
        raise ValueError("Expected identical test rows")
    b_preds = b_preds.reindex(a_preds.index)
    if not a_preds[["label", "tid"]].equals(b_preds[["label", "tid"]]):
        raise ValueError("Expected identical labels and TIC IDs per test row")
    y = a_preds["label"].to_numpy()
    pa = a_preds["probability"].to_numpy()
    pb = b_preds["probability"].to_numpy()
    stars = a_preds["tid"].to_numpy()
    ci = star_bootstrap(y, pa, pb, stars, n_boot=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED)
    return {
        "delta_roc_auc": metrics(y, pa)["roc_auc"] - metrics(y, pb)["roc_auc"],
        "delta_roc_auc_ci95": ci["auc_diff"],
        "paired_star_bootstrap_ci95": ci,
        "resamples": BOOTSTRAP_RESAMPLES,
        "seed": BOOTSTRAP_SEED,
    }


class FrozenFolds:
    """Adapt saved folds to the existing oof_predictions splitter interface."""

    def __init__(self, folds):
        self.folds = folds

    def split(self, X, y, groups):
        for fold in self.folds:
            yield np.asarray(fold["train"]), np.asarray(fold["test"])


class Benchmark:
    def __init__(self, data_path=DATA_PATH, splits_path=SPLITS_PATH):
        self.manifest = json.loads(Path(splits_path).read_text(encoding="utf-8"))
        self.protocols = self.manifest["protocols"]
        if self.manifest["dataset_sha256"] != sha256_lf(data_path):
            raise ValueError("Labelled CSV does not match the frozen dataset SHA-256")
        if self.manifest["splits_sha256"] != splits_digest(self.protocols):
            raise ValueError("Frozen protocols do not match the split SHA-256")
        self.splits_file_sha256 = sha256_lf(splits_path)
        self.data = load_labelled_data(data_path)
        self.features, self.full_columns = build_features(self.data)
        self.y = self.data["label"].to_numpy()

    def predictions(self, rows, probabilities, labels):
        result = self.data.loc[rows, ["tid"]].copy()
        result["label"] = labels[rows]
        result["probability"] = probabilities
        return result

    def evaluate(self, model_factory, feature_columns, protocol, *, labels=None, features=None):
        """Fit model_factory(seed) on each frozen train fold and score its test fold.

        Custom features must use the frozen CSV row order. Return metrics and the
        indexed probability table for paired comparisons.
        """
        columns = list(feature_columns)
        validate_features(columns)
        frame = self.features if features is None else features
        if not frame.index.equals(self.data.index):
            raise ValueError("Features must be indexed in frozen CSV row order")
        X = frame[columns]
        y = self.y if labels is None else np.asarray(labels)
        sums = np.zeros(len(y))
        counts = np.zeros(len(y), dtype=int)
        for repeat in self.protocols[protocol]:
            for train, test in FrozenFolds(repeat["folds"]).split(X, y, None):
                model = model_factory(repeat["seed"]).fit(X.iloc[train], y[train])
                sums[test] += model.predict_proba(X.iloc[test])[:, 1]
                counts[test] += 1
        rows = np.flatnonzero(counts)
        preds = self.predictions(rows, sums[rows] / counts[rows], y)
        return {"metrics": prediction_metrics(preds), "predictions": preds}

    def grouped_baselines(self):
        for columns in (self.full_columns, TOI_ONLY):
            validate_features(columns)
        runs = self.protocols[GROUPED]
        # The shared evaluator uses the repeat index as its model seed.
        if [run["seed"] for run in runs] != list(FOLD_SEEDS):
            raise ValueError("Unexpected seeds in the frozen grouped protocol")
        full, base = oof_predictions(
            lambda repeat: FrozenFolds(runs[repeat]["folds"]),
            self.features, self.y, self.data["tid"].to_numpy(),
            self.full_columns, TOI_ONLY, len(runs),
        )
        return [self.predictions(self.data.index, probs, self.y) for probs in (full, base)]

    def shuffled_check(self):
        labels = np.random.default_rng(SHUFFLE_SEED).permutation(self.y)
        return self.evaluate(make_model, self.full_columns, GROUPED, labels=labels)["metrics"]


def baseline_report(benchmark):
    report = {
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True
        ).strip(),
        "benchmark_script_sha256": sha256_lf(__file__),
        "versions": {"python": sys.version.split()[0], "numpy": np.__version__,
                     "pandas": pd.__version__, "scikit_learn": sklearn.__version__,
                     "lightgbm": lgb.__version__},
        "device": "cpu",
        "dataset_sha256": benchmark.manifest["dataset_sha256"],
        "splits_sha256": benchmark.manifest["splits_sha256"],
        "splits_file_sha256": benchmark.splits_file_sha256,
        "n_labelled_tois": len(benchmark.data),
        "n_positive": int(benchmark.y.sum()),
        "n_negative": int((benchmark.y == 0).sum()),
        "n_stars": int(benchmark.data["tid"].nunique()),
        "full_model_features": benchmark.full_columns,
        "toi_only_features": TOI_ONLY,
        "pr_auc_definition": "Average precision",
        "protocols": {},
    }
    grouped = benchmark.grouped_baselines()
    for protocol, repeats in benchmark.protocols.items():
        if protocol == GROUPED:
            full, base = grouped
        else:
            full, base = (benchmark.evaluate(make_model, cols, protocol)["predictions"]
                          for cols in (benchmark.full_columns, TOI_ONLY))
        report["protocols"][protocol] = {
            "seed": [repeat["seed"] for repeat in repeats],
            "n_train": [[len(fold["train"]) for fold in repeat["folds"]] for repeat in repeats],
            "n_test": len(full),
            "n_test_stars": int(full["tid"].nunique()),
            "full_model": prediction_metrics(full),
            "toi_only_baseline": prediction_metrics(base),
            "comparison": compare(full, base),
        }
    report["shuffled_labels"] = {"seed": SHUFFLE_SEED, **benchmark.shuffled_check()}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-splits", action="store_true")
    args = parser.parse_args()
    if args.freeze_splits:
        freeze_splits()
        print(f"Wrote {SPLITS_PATH}")
        return

    report = baseline_report(Benchmark())
    checks = {
        GROUPED: (0.926, 0.919, 0.003),
        **{time_protocol(cutoff): (expected, None, 0.005)
           for cutoff, expected in zip(TIME_CUTOFFS, (0.844, 0.869, 0.875), strict=True)},
    }
    failures = []
    for protocol, (expected_full, expected_base, tolerance) in checks.items():
        result = report["protocols"][protocol]
        for key, expected in (("full_model", expected_full), ("toi_only_baseline", expected_base)):
            observed = result[key]["roc_auc"]
            print(f"{protocol} {key}: ROC-AUC {observed:.6f}")
            if expected is not None and abs(observed - expected) > tolerance:
                failures.append(f"{protocol} {key}: {observed:.6f} outside {expected} +/- {tolerance}")
    shuffled_auc = report["shuffled_labels"]["roc_auc"]
    print(f"Shuffled labels: ROC-AUC {shuffled_auc:.6f}")
    if not 0.45 <= shuffled_auc <= 0.55:
        failures.append(f"Shuffled labels: {shuffled_auc:.6f} outside [0.45, 0.55]")
    report["acceptance"] = {"passed": not failures, "failures": failures}
    REPORT_PATH.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {REPORT_PATH}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
