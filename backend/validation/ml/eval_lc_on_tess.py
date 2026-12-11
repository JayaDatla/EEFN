"""Ticket 08: binary TESS vetting on the frozen, star-disjoint TOI splits."""

import hashlib
import json
import pickle
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.metrics import roc_auc_score

from benchmark import (
    BACKEND, GROUPED, OUTPUT_DIR, TIME_CUTOFFS, TOI_ONLY, Benchmark, FrozenFolds,
    compare, make_model, prediction_metrics, sha256_lf, time_protocol,
)
from fetch_kepler_large import ROOT as KEPLER_ROOT
from fetch_kepler_large import atomic_json, atomic_npz
from fetch_neighbours_labelled import read_identity_checkpoint
from fetch_tess_lc import BTJD_REF, MANIFEST, REPORT as COVERAGE, ROOT, product_path
from train_lc_branch import MODEL_PATH
from train_lightcurve_vetter import PARAMS, STELLAR_GROUP

from app.ml.lightcurve_features import (
    FEATURE_NAMES, build_feature_vector, detrend, stellar_features, transit_stats,
)

REPORT = OUTPUT_DIR / "lc_branch_tess_report.json"
FEATURE_CACHE = ROOT / "branch_a_features.npz"
FEATURE_CACHE_META = ROOT / "branch_a_features_provenance.json"
METHODS = ("toi_only", "kepler_transfer", "tess_only", "kepler_then_tess")
BRANCH_COLUMNS = [name for name in FEATURE_NAMES if name not in STELLAR_GROUP]
BRANCH_INDEX = np.array([FEATURE_NAMES.index(name) for name in BRANCH_COLUMNS])
DEPTH_INDEX = FEATURE_NAMES.index("depth")
KEPLER_ROUNDS = 150
TESS_CONTINUATION_ROUNDS = 150
SKY_MATCH_ARCSEC = 5.0


def native_features(time, flux, period, epoch, duration, stellar):
    """Reuse the shared physics features without the 29.4-minute rebin step."""
    duration_days = duration / 24
    if len(time) < 100 or period < 0.3 or duration_days <= 0 or period < 2.5 * duration_days:
        return None
    flat = detrend(time, flux, period, epoch, duration_days)
    features = {**transit_stats(time, flat, period, epoch, duration_days),
                **stellar_features(period, duration, stellar)}
    return np.array([features[name] for name in FEATURE_NAMES])


def observed_transits(time, period, epoch, duration):
    cycle = np.round((time - epoch) / period)
    in_transit = np.abs(time - epoch - cycle * period) <= duration / 48
    return len(np.unique(cycle[in_transit]))


def features_for_row(row, depth):
    if "product" not in row:
        return None, None, 0, row["reason"]
    path = product_path(row["product"])
    if not path.exists():
        return None, None, 0, "curve_not_cached"
    with np.load(path, allow_pickle=False) as curve:
        time, flux = curve["time"], curve["flux"]
    period, epoch, duration = row["period_days"], row["epoch_btjd"], row["duration_hours"]
    if period is None:
        return None, None, 0, "missing_period_for_folding"
    n_transits = observed_transits(time, period, epoch, duration)
    if not n_transits:
        return None, None, n_transits, "no_observed_transit"
    stellar = {"depth_ppm": depth}
    # Use the same presence/quality definition as Kepler, apart from the denser optional view.
    built = build_feature_vector(time, flux, period, epoch, duration, stellar)
    coarse = None
    if (built is not None and np.isfinite(built[0][DEPTH_INDEX])
            and np.isfinite(built[1]).all() and np.isfinite(built[2]).all()):
        coarse = built[0]
    native = native_features(time, flux, period, epoch, duration, stellar)
    if native is not None and not np.isfinite(native[DEPTH_INDEX]):
        native = None
    return coarse, native, n_transits, None if coarse is not None else "coarse_feature_check_failed"


def load_features(benchmark, records, manifest_hash):
    provenance = {
        "manifest_sha256": manifest_hash, "coverage_sha256": sha256_lf(COVERAGE),
        "featurizer_sha256": sha256_lf(BACKEND / "app" / "ml" / "lightcurve_features.py"),
        "script_sha256": sha256_lf(__file__),
    }
    if (FEATURE_CACHE.exists() and FEATURE_CACHE_META.exists()
            and json.loads(FEATURE_CACHE_META.read_text(encoding="utf-8")) == provenance):
        with np.load(FEATURE_CACHE, allow_pickle=False) as cached:
            arrays = {key: cached[key] for key in cached.files}
        return arrays, provenance

    coarse = np.full((len(records), len(FEATURE_NAMES)), np.nan)
    native = np.full_like(coarse, np.nan)
    n_transits = np.zeros(len(records), dtype=int)
    reasons = [""] * len(records)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(features_for_row, records, benchmark.data["pl_trandep"])
        for i, (binned_row, native_row, n, reason) in enumerate(results):
            if binned_row is not None:
                coarse[i] = binned_row
            if native_row is not None:
                native[i] = native_row
            n_transits[i] = n
            reasons[i] = reason or ""
            if (i + 1) % 300 == 0:
                print(f"Extracted TESS features for {i + 1}/{len(records)} TOIs", flush=True)
    arrays = {"coarse": coarse, "native": native, "observed": n_transits, "reasons": np.array(reasons)}
    atomic_npz(FEATURE_CACHE, **arrays)
    atomic_json(FEATURE_CACHE_META, provenance)
    return arrays, provenance


def unit_vectors(coords):
    ra, dec = np.deg2rad(coords).T
    return np.column_stack((np.cos(ra) * np.cos(dec), np.sin(ra) * np.cos(dec), np.sin(dec)))


def shared_kepler_stars(benchmark, kepler_rows):
    kepler_coord = np.array([[row["ra"], row["dec"]] for row in kepler_rows], dtype=float)
    tess_coord = benchmark.data[["ra", "dec"]].to_numpy(dtype=float)
    kepler_ok = np.isfinite(kepler_coord).all(axis=1)
    tess_ok = np.isfinite(tess_coord).all(axis=1)
    distance, _ = cKDTree(unit_vectors(kepler_coord[kepler_ok])).query(unit_vectors(tess_coord[tess_ok]))
    matched = distance <= 2 * np.sin(np.deg2rad(SKY_MATCH_ARCSEC / 3600) / 2)
    tics = benchmark.data["tid"].to_numpy()
    excluded = np.unique(tics[tess_ok][matched])
    include = tess_ok & ~np.isin(tics, excluded)
    return include, {
        "radius_arcsec": SKY_MATCH_ARCSEC, "excluded_tics": excluded.tolist(),
        "n_excluded_toi_rows_from_matched_tics": int(np.isin(tics, excluded).sum()),
        "n_toi_rows_without_coordinates": int((~tess_ok).sum()),
        "n_kepler_rows_without_coordinates": int((~kepler_ok).sum()),
    }


def gaia_aliases(benchmark):
    checkpoint = read_identity_checkpoint(benchmark.manifest["dataset_sha256"])
    ids = {int(tic): row["source_id"] for tic, row in checkpoint["targets"].items()
           if row["source_id"] is not None}
    counts = Counter(ids.values())
    duplicates = sorted(tic for tic, source in ids.items() if counts[source] > 1)
    excluded = benchmark.data["tid"].isin(duplicates).to_numpy()
    return ~excluded, {"n_verified_tic_ids": len(ids), "excluded_tics": duplicates,
                       "n_excluded_toi_rows": int(excluded.sum())}


def binary_model(seed, rounds):
    return lgb.LGBMClassifier(**{**PARAMS, "n_estimators": rounds}, random_state=seed, n_jobs=4)


def score_fold(train, test, seed, X, y, mode, base_features, kepler_model, pretrained, coarse_reference):
    if mode == "native":
        native = binary_model(seed, PARAMS["n_estimators"]).fit(X[train], y[train])
        coarse = binary_model(seed, PARAMS["n_estimators"]).fit(coarse_reference[train], y[train])
        return {"native_tess_only": native.predict_proba(X[test])[:, 1],
                "binned_tess_only": coarse.predict_proba(coarse_reference[test])[:, 1]}
    baseline = make_model(seed).fit(base_features.iloc[train][TOI_ONLY], y[train])
    tess = binary_model(seed, PARAMS["n_estimators"]).fit(X[train], y[train])
    transfer = binary_model(seed, TESS_CONTINUATION_ROUNDS).fit(X[train], y[train], init_model=pretrained)
    if transfer.booster_.current_iteration() <= pretrained.booster_.current_iteration():
        raise ValueError("TESS continued boosting did not add any trees")
    branch_input = np.full((len(test), len(FEATURE_NAMES)), np.nan)
    branch_input[:, BRANCH_INDEX] = X[test]
    return {
        "toi_only": baseline.predict_proba(base_features.iloc[test][TOI_ONLY])[:, 1],
        "kepler_transfer": kepler_model.predict_proba(branch_input)[:, 0],
        "tess_only": tess.predict_proba(X[test])[:, 1],
        "kepler_then_tess": transfer.predict_proba(X[test])[:, 1],
    }


def temporal_training_mask(protocol, records):
    if protocol == GROUPED:
        return np.ones(len(records), dtype=bool)
    cutoff = next(cutoff for cutoff in TIME_CUTOFFS if time_protocol(cutoff) == protocol)
    limit = pd.Timestamp(cutoff).to_julian_date() - BTJD_REF
    result = []
    for row in records:
        product = row.get("product", {})
        available = product.get("public_release_btjd")
        result.append(available is not None and max(available, product["end_btjd"]) <= limit)
    return np.array(result)


def predict_protocol(bench, protocol, X, usable, records, *, mode="primary",
                     kepler_model=None, pretrained=None, coarse_reference=None):
    models = METHODS if mode == "primary" else ("native_tess_only", "binned_tess_only")
    totals = {model: np.zeros(len(bench.y)) for model in models}
    n_predictions = np.zeros(len(bench.y), dtype=int)
    history = temporal_training_mask(protocol, records)
    folds = []
    tics = bench.data["tid"].to_numpy()
    for run in bench.protocols[protocol]:
        for train_all, test_all in FrozenFolds(run["folds"]).split(None, None, None):
            training_covered = train_all[usable[train_all]]
            train = training_covered[history[training_covered]]
            test = test_all[usable[test_all]]
            if np.intersect1d(tics[train], tics[test]).size:
                raise ValueError("A frozen split shares a TIC between train and test")
            if len(np.unique(bench.y[train])) < 2 or not len(test):
                raise ValueError(f"{protocol} has insufficient training or test coverage")
            probabilities = score_fold(
                train, test, run["seed"], X, bench.y, mode, bench.features,
                kepler_model, pretrained, coarse_reference,
            )
            for model, p in probabilities.items():
                totals[model][test] += p
            n_predictions[test] += 1
            folds.append({"seed": run["seed"], "n_train": len(train), "n_test": len(test),
                          "n_train_frozen": len(train_all), "n_test_frozen": len(test_all),
                          "n_train_excluded_by_sector_date": len(training_covered) - len(train),
                          "n_train_planet": int(bench.y[train].sum())})
    rows = np.flatnonzero(n_predictions)
    return {
        model: bench.predictions(rows, total[rows] / n_predictions[rows], bench.y)
        for model, total in totals.items()
    }, folds


def breakdown(predictions, labels):
    result = {}
    for group in sorted(np.unique(labels)):
        mask = labels == group
        model_results = {}
        for model, scores in predictions.items():
            sample = scores.iloc[mask]
            y = sample["label"].to_numpy()
            p = sample["probability"].to_numpy()
            model_results[model] = {
                "roc_auc": float(roc_auc_score(y, p)) if np.unique(y).size == 2 else None,
                "accuracy": float(np.mean((p >= 0.5) == y)),
                "brier": float(np.mean((p - y) ** 2)),
            }
        first = next(iter(predictions.values())).iloc[mask]
        result[group] = {"n": len(first), "n_tics": int(first["tid"].nunique()),
                         "n_planet": int(first["label"].sum()), "metrics": model_results}
    return result


def summaries(predictions, duration, n_transits, reference):
    rows = next(iter(predictions.values())).index.to_numpy()
    by_duration = np.select([duration[rows] < 2, duration[rows] <= 4], ["under_2h", "2_to_4h"], "over_4h")
    by_transits = np.where(n_transits[rows] >= 3, "3+", n_transits[rows].astype(str))
    short = by_duration == "under_2h"
    can_compare_short = np.unique(predictions[reference]["label"].to_numpy()[short]).size == 2
    return {
        "n_test": len(rows), "n_test_tics": int(predictions[reference]["tid"].nunique()),
        "metrics": {model: prediction_metrics(scores) for model, scores in predictions.items()},
        "paired_vs_reference": {model: compare(scores, predictions[reference])
                                for model, scores in predictions.items() if model != reference},
        "short_transits_paired_vs_reference": {
            model: compare(scores.iloc[short], predictions[reference].iloc[short])
            for model, scores in predictions.items() if model != reference
        } if can_compare_short else None,
        "by_duration": breakdown(predictions, by_duration),
        "by_observed_transits": breakdown(predictions, by_transits),
    }


def acceptance(protocols, model, comparison_key):
    grouped = protocols[GROUPED][comparison_key]
    if grouped is None:
        return {"accepted": None, "reason": "Grouped cohort has only one label"}
    forward = {protocol: values[comparison_key] for protocol, values in protocols.items()
               if protocol != GROUPED}
    unavailable = [name for name, comparisons in forward.items() if comparisons is None]
    negative = [name for name, comparisons in forward.items()
                if comparisons is not None and comparisons[model]["delta_roc_auc"] < 0]
    passes_grouped = grouped[model]["delta_roc_auc_ci95"][0] > 0
    return {"accepted": passes_grouped and not negative and not unavailable,
            "grouped_ci_above_zero": passes_grouped,
            "time_forward_negative_point_gain": negative, "time_forward_unavailable": unavailable}


def main():
    bench = Benchmark()
    manifest_hash = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))
    if coverage["manifest_sha256"] != manifest_hash or manifest["dataset_sha256"] != bench.manifest["dataset_sha256"]:
        raise ValueError("TESS acquisition does not match the frozen benchmark inputs")
    records = manifest["records"]
    ids = [(row["index"], row["tic"], row["toi"]) for row in records]
    if ids != [(i, int(row.tid), f"{row.toi:.2f}") for i, row in enumerate(bench.data.itertuples())]:
        raise ValueError("Manifest order does not match frozen TOI rows")

    with MODEL_PATH.open("rb") as stream:
        artifact = pickle.load(stream)
    if artifact["feature_names"] != FEATURE_NAMES or artifact["class_names"][0] != "Planet Transit":
        raise ValueError("Ticket 06 model is incompatible with branch A")
    kepler_training = KEPLER_ROOT / "kepler_large_training_set.npz"
    if hashlib.sha256(kepler_training.read_bytes()).hexdigest() != artifact["ticket_05_training_sha256"]:
        raise ValueError("Kepler batch does not match Ticket 06 pretraining data")
    kepler_rows = json.loads((KEPLER_ROOT / "kepler_large_metadata.json").read_text(encoding="utf-8"))["kois"]
    sky_include, sky_audit = shared_kepler_stars(bench, kepler_rows)
    unique_tics, alias_audit = gaia_aliases(bench)
    with np.load(kepler_training, allow_pickle=False) as training:
        pretrained = binary_model(0, KEPLER_ROUNDS).fit(training["features"][:, BRANCH_INDEX],
                                                       (training["labels"] == 0).astype(int))

    arrays, hashes = load_features(bench, records, manifest_hash)
    duration = np.array([row.get("duration_hours", np.nan) for row in records])
    coarse_ok = np.isfinite(arrays["coarse"][:, DEPTH_INDEX]) & (arrays["reasons"] == "")
    native_ok = np.isfinite(arrays["native"][:, DEPTH_INDEX])
    usable = coarse_ok & sky_include & unique_tics
    common = usable & native_ok
    X, native = arrays["coarse"][:, BRANCH_INDEX], arrays["native"][:, BRANCH_INDEX]

    report = {
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BACKEND, text=True).strip(),
        **hashes, "dataset_sha256": bench.manifest["dataset_sha256"], "splits_sha256": bench.manifest["splits_sha256"],
        "kepler_candidate_sha256": hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest(),
        "feature_columns": BRANCH_COLUMNS, "excluded_stellar_feature_columns": STELLAR_GROUP,
        "n_catalogue": len(records), "n_tess_with_cached_curve": coverage["n_with_data"],
        "n_binned_features": int(coarse_ok.sum()), "n_native_features": int(native_ok.sum()),
        "n_primary_cohort": int(usable.sum()), "n_native_common_cohort": int(common.sum()),
        "excluded_feature_reasons": dict(Counter(arrays["reasons"][arrays["reasons"] != ""])),
        "kepler_sky_overlap_audit": sky_audit,
        "tess_gaia_alias_audit": alias_audit,
        "seed": {"grouped": list(range(10)), "time_forward": 42, "kepler_pretraining": 0},
        "tess_only_lightgbm_params": PARAMS,
        "kepler_pretraining_boosting_rounds": pretrained.booster_.current_iteration(),
        "tess_continuation_boosting_rounds": TESS_CONTINUATION_ROUNDS,
        "comparison_reference": "TOI-only on identical covered train and test rows",
        "temporal_policy": "Frozen train fold restricted to sectors ending and publicly released by the cutoff; no test row moved into training.",
        "limitations": [
            "Selected sectors and current ephemerides are retrospective. This is not a historical decision-time or prospective test.",
            "TFOP dispositions may use the same light curves. Binary predictions describe agreement with these labels.",
            "The coordinate exclusion removes close sky matches to Kepler, but lacks an exact cross-mission ID link.",
            "No probability recalibration was fitted; check TESS Brier and ECE rather than reusing Kepler calibration.",
            "Observed transit counts use at least one quality-accepted native sample within a predicted transit window.",
        ],
        "protocols": {}, "native_cadence_experiment": {},
    }
    for protocol in bench.protocols:
        predictions, folds = predict_protocol(bench, protocol, X, usable, records,
                                              kepler_model=artifact["model"], pretrained=pretrained)
        primary = summaries(predictions, duration, arrays["observed"], "toi_only")
        report["protocols"][protocol] = {"folds": folds, **primary}
        print(protocol, {key: (round(val["roc_auc"], 5), round(val["ece_10"], 5))
                         for key, val in primary["metrics"].items()}, flush=True)

        predictions, folds = predict_protocol(bench, protocol, native, common, records,
                                              mode="native", coarse_reference=X)
        native_summary = summaries(predictions, duration, arrays["observed"], "binned_tess_only")
        report["native_cadence_experiment"][protocol] = {"folds": folds, **native_summary}
        print(protocol, "native minus matched binned",
              native_summary["paired_vs_reference"]["native_tess_only"]["delta_roc_auc"], flush=True)
        atomic_json(REPORT, report)
    report["acceptance"] = {
        model: {
            "overall": acceptance(report["protocols"], model, "paired_vs_reference"),
            "under_2h": acceptance(report["protocols"], model, "short_transits_paired_vs_reference"),
        }
        for model in METHODS if model != "toi_only"
    }
    atomic_json(REPORT, report)
    print(f"Wrote {REPORT}")


if __name__ == "__main__":
    main()
