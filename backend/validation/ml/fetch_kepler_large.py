"""Acquire and validate a reproducible batch of labelled Kepler light curves."""

import argparse
import csv
import hashlib
import io
import json
import logging
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import local
from xml.etree import ElementTree

import numpy as np
import requests
from astropy.io import fits

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "validation" / "scripts"))

from app.ml.lightcurve_features import FEATURE_NAMES, build_feature_vector  # noqa: E402
from fetch_real_kepler_dataset import (  # noqa: E402
    FIELDS,
    LABEL_NAMES,
    LABEL_QUERIES,
    NASA_TAP_URL,
    _get_with_retry,
)

ROOT = BACKEND / "data" / "ml" / "kepler_large"
ARCHIVE = "https://stpubdata.s3.amazonaws.com/"
SEED = 42
MAX_STARS = 1500
# Lightkurve 2.6.0 KeplerQualityFlags.DEFAULT_BITMASK.
QUALITY_MASK = 1130799
BKJD_REFERENCE = 2454833
DEPTH_INDEX = FEATURE_NAMES.index("depth")
S3_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
WORKER = local()
LOG = logging.getLogger(__name__)


def atomic_json(path, value):
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def atomic_npz(path, **arrays):
    temporary = path.with_suffix(".npz.tmp")
    with temporary.open("wb") as file:
        np.savez(file, **arrays)
    temporary.replace(path)


def load_catalogue():
    """Freeze the NASA catalogue and KIC selection for resumable runs."""
    path = ROOT / "catalogue.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    fields = f"kepoi_name,{FIELDS}"
    eligible = "kepid IS NOT NULL AND koi_period > 0 AND koi_duration > 0 AND koi_time0bk IS NOT NULL"
    rows = {}
    for label, predicate in LABEL_QUERIES:
        query = f"SELECT {fields} FROM cumulative WHERE ({predicate}) AND {eligible}"
        response = _get_with_retry(NASA_TAP_URL, {"query": query, "format": "json"}, timeout=60)
        items = response.json()
        if not isinstance(items, list) or not items:
            raise ValueError(f"No KOI catalogue rows for class {label}")
        LOG.info("NASA catalogue class %s: %s KOIs", LABEL_NAMES[label], len(items))
        for row in items:
            koi = row["kepoi_name"]
            if koi in rows:
                raise ValueError(f"Unexpected duplicate labelled KOI {koi}")
            rows[koi] = {**row, "kepid": int(row["kepid"]), "label": label}
    stars = sorted({row["kepid"] for row in rows.values()})
    random.Random(SEED).shuffle(stars)
    document = {"seed": SEED, "kic_order": stars, "kois": [rows[koi] for koi in sorted(rows)]}
    atomic_json(path, document)
    return document


def get_archive(key="", params=None):
    """Reuse one HTTPS connection per worker and retry transient archive errors."""
    if not hasattr(WORKER, "session"):
        WORKER.session = requests.Session()
    for attempt in range(4):
        try:
            response = WORKER.session.get(ARCHIVE + key, params=params, timeout=(12, 45))
            response.raise_for_status()
            return response.content
        except requests.HTTPError as exc:
            code = exc.response.status_code
            if code not in {408, 429, 500, 502, 503, 504} or attempt == 3:
                raise
            retry_after = exc.response.headers.get("Retry-After", "")
            delay = max(2 ** attempt, int(retry_after)) if retry_after.isdecimal() else 2 ** attempt
        except requests.RequestException:
            if attempt == 3:
                raise
            delay = 2 ** attempt
        time.sleep(delay)


def list_products(kic):
    kid = f"{kic:09d}"
    prefix = f"kepler/public/lightcurves/{kid[:4]}/{kid}/"
    xml = ElementTree.fromstring(get_archive(params={"list-type": "2", "prefix": prefix}))
    if xml.findtext("s3:IsTruncated", namespaces=S3_NS) != "false":
        raise ValueError(f"Incomplete archive listing for KIC {kic}")
    products = []
    for entry in xml.findall("s3:Contents", S3_NS):
        key = entry.findtext("s3:Key", namespaces=S3_NS)
        if key.startswith(prefix) and key.endswith("_llc.fits"):
            products.append((key, int(entry.findtext("s3:Size", namespaces=S3_NS))))
    return sorted(products)


def read_quarter(content, kic):
    """Read quality-filtered, median-normalized PDCSAP samples in BKJD."""
    with fits.open(io.BytesIO(content), memmap=False) as hdus:
        if int(hdus[0].header["KEPLERID"]) != kic:
            raise ValueError("FITS target does not match the requested KIC")
        curve = hdus["LIGHTCURVE"]
        reference = curve.header["BJDREFI"] + curve.header["BJDREFF"]
        table = curve.data
        t = np.asarray(table["TIME"], dtype=np.float64) + (reference - BKJD_REFERENCE)
        f = np.asarray(table["PDCSAP_FLUX"], dtype=np.float64)
        valid = np.isfinite(t) & np.isfinite(f) & ((table["SAP_QUALITY"] & QUALITY_MASK) == 0)
        t, f = t[valid], f[valid]
    if f.size:
        level = float(np.median(f))
        if level > 0:
            return t, f / level
    return np.empty(0), np.empty(0)


def download_quarter(kic, product):
    key, listed_size = product
    content = get_archive(key)
    if len(content) != listed_size:
        raise ValueError(f"Incorrect FITS size for {key}")
    return read_quarter(content, kic)


def download_star(kic, product_pool=None):
    path = ROOT / "curves" / f"{kic}.npz"
    if path.is_file():
        return "cached"
    products = list_products(kic)
    if not products:
        return "no_long_cadence_products"
    if product_pool is None:
        quarters = [download_quarter(kic, product) for product in products]
    else:
        quarters = list(product_pool.map(download_quarter, [kic] * len(products), products))
    t = np.concatenate([quarter[0] for quarter in quarters])
    f = np.concatenate([quarter[1] for quarter in quarters])
    ordered_time, idx = np.unique(t, return_index=True)
    if len(ordered_time) < 100:
        return "fewer_than_100_cadences"
    atomic_npz(path, time=ordered_time, flux=f[idx],
               products=np.array([key for key, _ in products]),
               archive_bytes=sum(size for _, size in products))
    return "downloaded"


def download_batch(stars, workers, product_workers):
    statuses = {}
    with (ThreadPoolExecutor(max_workers=product_workers) as products,
          ThreadPoolExecutor(max_workers=workers) as pool):
        jobs = {pool.submit(download_star, kic, products): kic for kic in stars}
        for job in as_completed(jobs):
            kic = jobs[job]
            try:
                statuses[kic] = job.result()
            except (requests.RequestException, ValueError, OSError, KeyError, ElementTree.ParseError) as exc:
                statuses[kic] = f"{type(exc).__name__}: {exc}"
                LOG.warning("KIC %s failed: %s", kic, statuses[kic])
            if len(statuses) % 50 == 0 or len(statuses) == len(stars):
                counts = Counter(statuses.values())
                LOG.info("Acquisition %d/%d. %d downloaded, %d cached",
                         len(statuses), len(stars), counts["downloaded"], counts["cached"])
    return statuses


def validate_star(kic, rows):
    with np.load(ROOT / "curves" / f"{kic}.npz", allow_pickle=False) as curve:
        time_bkjd, flux = curve["time"], curve["flux"]
        sizes = (len(curve["products"]), int(curve["archive_bytes"]))
    if (len(time_bkjd) < 100 or time_bkjd.shape != flux.shape
            or not np.isfinite(time_bkjd).all() or not np.isfinite(flux).all()
            or np.any(np.diff(time_bkjd) <= 0)):
        raise ValueError(f"Cached KIC {kic} has invalid cadence arrays")
    usable, failures = [], {}
    for row in rows:
        result = build_feature_vector(
            time_bkjd, flux, row["koi_period"], row["koi_time0bk"], row["koi_duration"],
            {"teff": row["koi_steff"], "rstar": row["koi_srad"], "depth_ppm": row["koi_depth"]},
        )
        if result is None:
            failures[row["kepoi_name"]] = "shared_feature_builder_rejected"
            continue
        features, global_view, local_view = result
        if not np.isfinite(features[DEPTH_INDEX]):
            failures[row["kepoi_name"]] = "no_measurable_transit_core_depth"
        elif not np.isfinite(global_view).all() or not np.isfinite(local_view).all():
            failures[row["kepoi_name"]] = "nonfinite_folded_view"
        else:
            usable.append((row, features, global_view, local_view))
    return usable, failures, sizes


def duration_bin(hours):
    if hours < 2:
        return "under_2h"
    if hours <= 4:
        return "2_to_4h"
    return "over_4h"


def verify_batch(stars, rows, statuses, workers):
    selected = set(stars)
    by_star = defaultdict(list)
    for row in rows:
        if row["kepid"] in selected:
            by_star[row["kepid"]].append(row)
    available = [kic for kic in stars if (ROOT / "curves" / f"{kic}.npz").is_file()]
    usable, rejected = [], {}
    products, archive_bytes = 0, 0
    with ThreadPoolExecutor(max_workers=min(4, workers)) as pool:
        jobs = [pool.submit(validate_star, kic, by_star[kic]) for kic in available]
        for i, job in enumerate(as_completed(jobs), start=1):
            accepted, failures, (n_products, n_bytes) = job.result()
            usable.extend(accepted)
            rejected.update(failures)
            products += n_products
            archive_bytes += n_bytes
            if i % 100 == 0:
                LOG.info("Validated %d/%d light curves. %d usable KOIs so far", i, len(jobs), len(usable))
    usable.sort(key=lambda item: item[0]["kepoi_name"])
    if not usable:
        raise ValueError("No usable KOIs verified")
    selected_rows, features, global_views, local_views = zip(*usable)
    labels = np.array([row["label"] for row in selected_rows], dtype=np.int64)
    groups = np.array([row["kepid"] for row in selected_rows], dtype=np.int64)
    atomic_npz(ROOT / "kepler_large_training_set.npz", features=np.stack(features),
               global_views=np.stack(global_views), local_views=np.stack(local_views),
               feature_names=np.array(FEATURE_NAMES), labels=labels, groups=groups,
               koi=np.array([row["kepoi_name"] for row in selected_rows]))
    bins_by_class = {name: Counter() for name in LABEL_NAMES.values()}
    bins = Counter()
    for row in selected_rows:
        bucket = duration_bin(row["koi_duration"])
        bins[bucket] += 1
        bins_by_class[LABEL_NAMES[row["label"]]][bucket] += 1
    metadata = {
        "seed": SEED, "catalogue_sha256": hashlib.sha256((ROOT / "catalogue.json").read_bytes()).hexdigest(),
        "catalogue_source": NASA_TAP_URL, "light_curve_source": ARCHIVE,
        "quality_mask": QUALITY_MASK, "flux_column": "PDCSAP_FLUX", "time_system": "BKJD",
        "label_mapping": {label: {"name": LABEL_NAMES[label], "catalogue_predicate": predicate}
                          for label, predicate in LABEL_QUERIES},
        "selected_stars": len(stars), "stars_with_cached_curves": len(available),
        "selected_kois": sum(map(len, by_star.values())), "usable_stars": len(set(groups.tolist())),
        "usable_kois": len(selected_rows), "fits_products": products, "archive_product_bytes": archive_bytes,
        "stitched_cache_bytes": sum((ROOT / "curves" / f"{kic}.npz").stat().st_size for kic in available),
        "duration_counts": dict(bins), "duration_counts_by_class": bins_by_class,
        "class_counts": {name: sum(counts.values()) for name, counts in bins_by_class.items()},
        "kois_without_cached_curves": sum(len(by_star[kic]) for kic in selected - set(available)),
        "stars_without_curves": {kic: statuses.get(kic, "no_cache") for kic in sorted(selected - set(available))},
        "rejected_kois_with_curves": rejected,
        "kois": selected_rows,
    }
    atomic_json(ROOT / "kepler_large_metadata.json", metadata)
    LOG.info("%d usable KOIs on %d stars. Duration counts: %s",
             len(selected_rows), metadata["usable_stars"], dict(bins))
    return len(selected_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stars", type=int, default=1200)
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 13), metavar="1–12")
    parser.add_argument("--product-workers", type=int, default=32, choices=range(1, 49), metavar="1–48")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.stars <= MAX_STARS:
        parser.error(f"--stars must be between 1 and {MAX_STARS}")
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "curves").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(ROOT / "kepler_large.log", encoding="utf-8")],
    )
    if args.verify_only and not (ROOT / "catalogue.json").is_file():
        parser.error("--verify-only requires a frozen local catalogue")
    catalogue = load_catalogue()
    stars = catalogue["kic_order"][:args.stars]
    if args.verify_only:
        status_path = ROOT / "download_status.json"
        statuses = {int(kic): result for kic, result in json.loads(status_path.read_text()).items()} if status_path.is_file() else {}
    else:
        statuses = download_batch(stars, args.workers, args.product_workers)
        atomic_json(ROOT / "download_status.json", statuses)
    usable = verify_batch(stars, catalogue["kois"], statuses, args.workers)
    if args.stars >= 1200 and usable < 1000:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
