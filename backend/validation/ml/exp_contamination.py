"""Evaluate Ticket 04's Gaia neighbour features on the Ticket 01 frozen splits."""

import hashlib
import json
import subprocess
import sys
from collections import Counter

import lightgbm
import numpy as np
import pandas as pd
import sklearn

from benchmark import BACKEND, GROUPED, LGBM_PARAMS, OUTPUT_DIR, TOI_ONLY, Benchmark, compare, make_model, sha256_lf
from fetch_neighbours_labelled import LIVE_CACHE, cached_file, read_cached_payload, read_identity_checkpoint

sys.path.insert(0, str(BACKEND))
from app.ml.vet.contamination import contamination_features  # noqa: E402

REPORT = OUTPUT_DIR / "exp_contamination_report.json"
COMPARISONS = {
    "toi_plus_branch_b_vs_toi_only": ("toi_plus_branch_b", "toi_only"),
    "full_plus_branch_b_vs_full": ("full_plus_branch_b", "full_catalog"),
    "branch_b_vs_chance": ("branch_b", "chance"),
}


def gaia_features(tic_ids):
    """Extract one feature vector per TIC and align it to the frozen TOI rows."""
    digest = hashlib.sha256()
    summary = Counter()
    per_star = {}
    for tid in sorted(tic_ids.unique()):
        path = cached_file(tid)
        payload = read_cached_payload(tid, path)
        if payload is None:
            summary["missing_files"] += 1
            digest.update(f"{tid}:missing\n".encode("ascii"))
            continue
        fields = contamination_features(payload)
        per_star[tid] = fields
        if path.is_relative_to(LIVE_CACHE):
            summary["live_files"] += 1
            summary["live_files_at_400_source_limit"] += payload["n_sources"] == 400
        else:
            summary["downloaded_files"] += 1
        summary["matched_targets"] += fields["has_target_match"]
        digest.update(f"{tid}:{sha256_lf(path)}\n".encode("ascii"))

    if len(per_star) < 0.95 * tic_ids.nunique():
        raise ValueError("Local Gaia cache is below Ticket 03's 95% coverage target")
    by_star = pd.DataFrame.from_dict(per_star, orient="index", dtype=float)
    aligned = by_star.reindex(tic_ids.to_numpy()).set_axis(tic_ids.index)
    return aligned, {"sha256": digest.hexdigest(), "counts": dict(summary)}


def evaluate_protocol(benchmark, features, models, protocol):
    evaluations = {
        name: benchmark.evaluate(make_model, columns, protocol, features=features)
        for name, columns in models.items()
    }
    predictions = {name: result["predictions"] for name, result in evaluations.items()}
    predictions["chance"] = predictions["branch_b"].assign(probability=0.5)
    comparisons = {
        name: compare(predictions[augmented], predictions[baseline])
        for name, (augmented, baseline) in COMPARISONS.items()
    }
    metrics = {name: result["metrics"] for name, result in evaluations.items()}
    print(f"{protocol} (n={len(predictions['full_catalog'])})", flush=True)
    for name, paired in comparisons.items():
        low, high = paired["delta_roc_auc_ci95"]
        print(f"  {name}: {paired['delta_roc_auc']:+.6f} [{low:+.6f}, {high:+.6f}]", flush=True)
    runs = benchmark.protocols[protocol]
    return {
        "seed": [repeat["seed"] for repeat in runs],
        "n_train": [[len(fold["train"]) for fold in repeat["folds"]] for repeat in runs],
        "n_test": len(predictions["full_catalog"]),
        "n_test_stars": int(predictions["full_catalog"]["tid"].nunique()),
        "model_metrics": metrics,
        "comparisons": comparisons,
    }


def acceptance(protocols, comparison):
    grouped = protocols[GROUPED]["comparisons"][comparison]
    negative_cutoffs = [
        protocol for protocol, result in protocols.items()
        if protocol != GROUPED and result["comparisons"][comparison]["delta_roc_auc"] < 0
    ]
    grouped_pass = grouped["delta_roc_auc_ci95"][0] > 0
    return {
        "accepted": grouped_pass and not negative_cutoffs,
        "grouped_ci_excludes_zero_in_favour_of_branch_b": grouped_pass,
        "time_forward_protocols_with_negative_point_gain": negative_cutoffs,
    }


def audit_branch_signal(benchmark, branch):
    """Describe plausible sources of standalone signal without refitting anything."""
    checkpoint = read_identity_checkpoint(benchmark.manifest["dataset_sha256"])
    source_by_tic = {int(tid): item["source_id"] for tid, item in checkpoint["targets"].items()}
    ids = benchmark.data["tid"].map(source_by_tic).to_numpy()
    shared_ids = Counter(source_id for source_id in source_by_tic.values() if source_id is not None)
    by_label = branch.assign(label=benchmark.y).groupby("label")
    medians = by_label[["target_G", "n_neigh_63"]].median().to_dict(orient="index")
    match_rates = branch.assign(label=benchmark.y).groupby("has_target_match")["label"].agg(["size", "mean"])
    overlaps = {}
    for protocol, repeats in benchmark.protocols.items():
        counts = []
        for repeat in repeats:
            overlap = 0
            for fold in repeat["folds"]:
                training_ids = {source_id for source_id in ids[fold["train"]] if isinstance(source_id, str)}
                overlap += sum(source_id in training_ids for source_id in ids[fold["test"]])
            counts.append(overlap)
        overlaps[protocol] = counts
    return {
        "gaia_identity_audit_available": bool(source_by_tic),
        "verified_gaia_ids_shared_by_multiple_tics": sum(n > 1 for n in shared_ids.values()),
        "test_rows_sharing_verified_gaia_id_with_training_per_repeat": overlaps if source_by_tic else None,
        "feature_medians_by_label": medians,
        "label_rate_by_target_match": {
            str(int(match)): {"n": int(row["size"]), "positive_rate": row["mean"]}
            for match, row in match_rates.iterrows()
        },
    }


def main():
    benchmark = Benchmark()
    branch, cache_manifest = gaia_features(benchmark.data["tid"])
    columns = branch.columns.to_list()
    features = benchmark.features.join(branch)
    models = {
        "toi_only": TOI_ONLY,
        "toi_plus_branch_b": TOI_ONLY + columns,
        "full_catalog": benchmark.full_columns,
        "full_plus_branch_b": benchmark.full_columns + columns,
        "branch_b": columns,
    }
    report = {
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True
        ).strip(),
        "script_sha256": sha256_lf(__file__),
        "dataset_sha256": benchmark.manifest["dataset_sha256"],
        "splits_sha256": benchmark.manifest["splits_sha256"],
        "splits_file_sha256": benchmark.splits_file_sha256,
        "cache_manifest": cache_manifest,
        "versions": {
            "python": sys.version.split()[0], "numpy": np.__version__, "pandas": pd.__version__,
            "scikit_learn": sklearn.__version__, "lightgbm": lightgbm.__version__,
        },
        "device": "cpu",
        "labelled_tois": len(benchmark.data),
        "labelled_tics": int(benchmark.data["tid"].nunique()),
        "lightgbm_params": LGBM_PARAMS,
        "model_features": models,
        "comparison_models": COMPARISONS,
        "pr_auc_definition": "Average precision",
        "acceptance_rule": "Grouped paired 95% CI lower bound > 0 and delta ROC-AUC >= 0 at every time-forward cutoff.",
        "branch_signal_audit": audit_branch_signal(benchmark, branch),
        "caveats": [
            "The existing live fields use a 150 arcsec search and a 400 source cap. "
            "Supplemental fields use 180 arcsec including the margin and exact Gaia IDs.",
            "TFOP may have used neighbour evidence in assigning labels. "
            "Branch B is partly independent evidence.",
            "Branch B includes target G magnitude and target match, so standalone performance "
            "can include brightness and coverage patterns as well as neighbour effects.",
        ],
        "protocols": {
            protocol: evaluate_protocol(benchmark, features, models, protocol)
            for protocol in benchmark.protocols
        },
    }
    report["acceptance"] = {
        name: acceptance(report["protocols"], name)
        for name in COMPARISONS if name != "branch_b_vs_chance"
    }
    REPORT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {REPORT}", flush=True)


if __name__ == "__main__":
    main()
