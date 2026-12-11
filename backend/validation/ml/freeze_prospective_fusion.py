"""Freeze the research-only Ticket 13 stack and policy without querying outcomes."""

import hashlib
import json
import pickle
import subprocess
from datetime import datetime, timezone

import lightgbm
import numpy as np
import pandas as pd
import sklearn

from benchmark import BACKEND, OUTPUT_DIR
from calibrate import calibration_split
from fetch_kepler_large import atomic_json
from train_fusion import FusionData, fit_stack, verify_disjoint
from app.ml.vet.calibration import fit_calibrators, log_odds
from app.ml.vet.fusion import BRANCH_SETS, predict_fusion

MODEL = OUTPUT_DIR / "prospective_fusion_frozen.pkl"
POLICY = OUTPUT_DIR / "prospective_fusion_policy.json"
SNAPSHOTS = BACKEND / "app" / "ml" / "prospective"
SNAPSHOT = "snapshot_20261013_first.json"
SEED = 42


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def score_frozen(artifact, features):
    """Return frozen research probabilities for rows with usable A and B inputs."""
    raw = predict_fusion(artifact, features)
    return artifact["calibrator"].predict_proba(log_odds(raw))[:, 1]


def main():
    if MODEL.exists() or POLICY.exists():
        raise SystemExit("The prospective freeze already exists. Keep the registered files immutable.")
    registration = next(row for row in json.loads((SNAPSHOTS / "MANIFEST.json").read_text())
                        if row["file"] == SNAPSHOT)
    raw_snapshot = (SNAPSHOTS / SNAPSHOT).read_bytes()
    if sha256(raw_snapshot) != registration["sha256"]:
        raise ValueError("Registered cohort hash mismatch")
    # The October file is the original unresolved cohort. Use identifiers
    # only to exclude cohort members from fit and calibration.
    rows = json.loads(raw_snapshot)["rows"]
    if len(rows) != registration["n_candidates"]:
        raise ValueError("Registered cohort count mismatch")
    tics = {int(row["tic"]) for row in rows}
    tois = {f"{float(row['toi']):.2f}" for row in rows}
    registered_at = pd.Timestamp(registration["created_at"])
    now = datetime.now(timezone.utc)
    data = FusionData()
    catalogue = data.bench.data
    label_vintage = pd.to_datetime(catalogue["release_date"], utc=True, errors="raise")
    label_update = pd.to_datetime(catalogue["rowupdate"], utc=True, errors="raise")
    cohort_overlap = catalogue["tid"].isin(tics) | catalogue["toi"].map(lambda toi: f"{toi:.2f}").isin(tois)
    release_limit = pd.Timestamp(now).to_julian_date() - 2457000.0
    eligible_sector = np.array([
        product.get("public_release_btjd") is not None
        and max(product["public_release_btjd"], product["end_btjd"]) <= release_limit
        for row in data.records for product in [row.get("product", {})]
    ])
    eligible = data.usable & eligible_sector & ~cohort_overlap.to_numpy()
    eligible &= ((label_vintage < registered_at) & (label_update < registered_at)).to_numpy()
    fit, cal = calibration_split(data, np.flatnonzero(eligible), SEED, "forward")
    verify_disjoint(data.stars, fit, cal)
    branches = BRANCH_SETS["independent"]
    models, metas = fit_stack(data, fit, SEED, {"independent": branches})
    artifact = {"branches": branches, "branch_models": models, "meta": metas["independent"],
                "feature_columns": {name: data.columns[name] for name in branches}}
    inputs = {name: data.X[name][cal] for name in branches}
    raw = predict_fusion(artifact, inputs)
    artifact["calibrator"] = fit_calibrators(raw, data.y[cal])["sigmoid"]
    model_bytes = pickle.dumps(artifact, protocol=4)
    scores = score_frozen(pickle.loads(model_bytes), inputs)
    if not np.isfinite(scores).all() or not ((0 <= scores) & (scores <= 1)).all():
        raise ValueError("Frozen artifact failed the offline probability check")

    policy = {
        "version": 1, "research_only": True, "frozen_at_utc": now.isoformat(),
        "training_base_git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True).strip(),
        "snapshot": registration, "artifact": MODEL.name, "artifact_sha256": sha256(model_bytes),
        "seed": SEED, "n_train": len(fit), "n_calibration": len(cal),
        "n_train_tics": len(np.unique(data.stars[fit])), "n_calibration_tics": len(np.unique(data.stars[cal])),
        "n_frozen_cohort_overlap_excluded": int(cohort_overlap.sum()),
        "versions": {"lightgbm": lightgbm.__version__, "scikit_learn": sklearn.__version__, "numpy": np.__version__},
        "model": "Light curve + Gaia neighbour stack with sigmoid calibration on a disjoint, recent training-side TIC holdout",
        "features": artifact["feature_columns"], "input_provenance": data.provenance,
        "training_labels": "Use only the committed May 2026 labelled CSV, with catalogue release and row update before cohort registration.",
        "class_threshold": 0.5, "unsure_band": {"lower_inclusive": 0.35, "upper_exclusive": 0.65},
        "grade_lower_bounds": {"A": 0.9, "B": 0.75, "C": 0.5, "D": 0.25, "F": 0.0},
        "scoring_inputs": [
            "Use the registered TOI and TIC identifiers. Use the Ticket 07 sector-selection rule among public two-minute SPOC products with observation end and release at or before the freeze timestamp.",
            "Use ephemerides and transit depth with documented availability by the freeze timestamp, without using later disposition fields. Apply Ticket 08 quality and coarse feature checks and the frozen A column order.",
            "Use Gaia DR3 neighbours and the Ticket 02 extractor with the frozen B column order. Mark unavailable evidence explicitly.",
            "Record missing score for unusable or unauditable inputs, without thresholding a fabricated score. Save and hash input provenance and predictions before joining outcomes.",
        ],
        "evaluation": {
            "first_look_not_before": "2027-04-01", "minimum_resolved": 60,
            "labels": {"CP": 1, "KP": 1, "FP": 0, "FA": 0},
            "metrics": ["ROC-AUC", "PR-AUC", "Brier", "10-bin ECE", "coverage", "answered accuracy"],
            "uncertainty": "2,000 TIC bootstrap draws, seed 0; report sample counts and class support.",
            "limits": "The cohort predates this model freeze. Report all eligible resolved cases and distinguish outcomes independently documented after the freeze. Outcomes with unknown timing cannot establish prospective performance.",
        },
    }
    with MODEL.open("xb") as file:
        file.write(model_bytes)
    atomic_json(POLICY, policy)
    print(f"Frozen SHA-256 {policy['artifact_sha256']}. Fit {len(fit)} rows and calibrated on {len(cal)}.")


if __name__ == "__main__":
    main()
