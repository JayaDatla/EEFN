"""Ticket 10: fit calibrators on predictions from a disjoint training-side fold."""

import json
import subprocess

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from benchmark import BACKEND, GROUPED, OUTPUT_DIR, prediction_metrics, sha256_lf
from fetch_kepler_large import atomic_json
from train_fusion import FusionData, fit_stack, pooled, score_stack, verify_disjoint
from app.ml.vet.calibration import abstention, calibrated_probabilities, fit_calibrators, reliability
from app.ml.vet.fusion import BRANCH_SETS

REPORT = OUTPUT_DIR / "calibration_report.json"
VARIANTS = {name: BRANCH_SETS[name] for name in ("independent", "full")}


def calibration_split(data, rows, seed, protocol):
    if protocol == GROUPED:
        splitter = StratifiedGroupKFold(5, shuffle=True, random_state=seed)
        fit, cal = next(splitter.split(data.X["A"][rows], data.y[rows], data.stars[rows]))
        return rows[fit], rows[cal]

    dates = pd.to_datetime(data.bench.data.iloc[rows]["toi_created"], errors="raise")
    recent = dates.groupby(data.stars[rows]).max().sort_values(kind="stable")
    cutoff = recent.iloc[-max(1, int(np.ceil(len(recent) / 5)))]
    cal = dates.ge(cutoff).to_numpy()
    # Drop early siblings of a calibration star so chronology and grouping both hold.
    fit = ~cal & ~np.isin(data.stars[rows], data.stars[rows[cal]])
    return rows[fit], rows[cal]


def evaluate(data, protocol):
    records, folds = [], []
    for i, (seed, train, test) in enumerate(data.splits(protocol), 1):
        fit, cal = calibration_split(data, train, seed, protocol)
        verify_disjoint(data.stars, fit, cal)
        verify_disjoint(data.stars, cal, test)
        stack = fit_stack(data, fit, seed, VARIANTS)
        cal_scores = score_stack(data, stack, cal, VARIANTS)
        test_scores = score_stack(data, stack, test, VARIANTS)
        scores = {}
        for model in VARIANTS:
            calibrators = fit_calibrators(cal_scores[model], data.y[cal])
            for method, p in calibrated_probabilities(calibrators, test_scores[model]).items():
                scores[f"{model}:{method}"] = p
        records.append((test, scores))
        folds.append({"seed": seed, "n_train": len(fit), "n_calibration": len(cal),
                      "n_calibration_planet": int(data.y[cal].sum()), "n_test": len(test)})
        if i % 5 == 0:
            print(f"{protocol}: calibrated {i} outer folds", flush=True)
    predictions = pooled(data, records)
    models = {}
    for model in VARIANTS:
        methods = {}
        for method in ("raw", "isotonic", "sigmoid"):
            frame = predictions[f"{model}:{method}"]
            p, y = frame["probability"].to_numpy(), frame["label"].to_numpy()
            methods[method] = {
                **prediction_metrics(frame), "reliability": reliability(p, y), "abstention": abstention(p, y),
            }
        raw = methods["raw"]
        for method in ("isotonic", "sigmoid"):
            methods[method]["delta_brier_vs_raw"] = methods[method]["brier"] - raw["brier"]
            methods[method]["delta_ece_vs_raw"] = methods[method]["ece_10"] - raw["ece_10"]
        models[model] = methods
    return {"n_test": len(next(iter(predictions.values()))), "folds": folds, "models": models}


def decisions(protocols):
    result = {}
    for model in VARIANTS:
        forward = {name: value["models"][model] for name, value in protocols.items() if name != GROUPED}
        methods = {}
        for method in ("isotonic", "sigmoid"):
            worse = [name for name, scores in forward.items()
                     if scores[method]["delta_brier_vs_raw"] > 0 or scores[method]["delta_ece_vs_raw"] > 0]
            methods[method] = {"passes": not worse, "time_forward_cutoffs_worse": worse}
        result[model] = methods
    return result


def main():
    data = FusionData()
    report = {
        **data.provenance,
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True).strip(),
        "calibration_script_sha256": sha256_lf(__file__),
        "seed": {"grouped": list(range(10)), "forward": 42},
        "policy": "Both Brier and 10-bin ECE must be no worse than the matched raw stack at every forward cutoff.",
        "calibration_split": "A TIC-disjoint grouped fold, or the latest roughly 20% of outer training TICs forward in time.",
        "comparison": "Raw and calibrated probabilities share exactly the same fitted stack and test rows. Test scores are averaged after calibration.",
        "abstention_rule": "Decline when low <= score < high; answer otherwise using a 0.5 class threshold.",
        "protocols": {},
    }
    for protocol in data.bench.protocols:
        report["protocols"][protocol] = evaluate(data, protocol)
        print(protocol, {model: {method: (round(v["brier"], 5), round(v["ece_10"], 5))
                                 for method, v in methods.items()}
                         for model, methods in report["protocols"][protocol]["models"].items()}, flush=True)
        atomic_json(REPORT, report)
    report["acceptance"] = decisions(report["protocols"])
    atomic_json(REPORT, report)


if __name__ == "__main__":
    main()
