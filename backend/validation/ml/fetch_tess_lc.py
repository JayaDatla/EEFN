"""Resolve one SPOC two-minute sector per labelled TOI and cache native cadences."""

import argparse
import csv
import hashlib
import io
import json
import logging
import math
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from threading import local

import numpy as np
import pandas as pd
import requests
from astropy.io import fits

from benchmark import BACKEND, OUTPUT_DIR, Benchmark
from fetch_kepler_large import atomic_json, atomic_npz
from tess_transfer_check import DATA as TESS_CATALOGUE

ROOT = BACKEND / "data" / "ml" / "tess_lc"
MANIFEST = ROOT / "manifest.json"
REPORT = OUTPUT_DIR / "tess_lc_coverage.json"
MAST = "https://mast.stsci.edu/api/v0/invoke"
MAST_FILE = "https://mast.stsci.edu/api/v0.1/Download/file"
AWS = "https://stpubdata.s3.amazonaws.com/tess/public/tid"
NASA = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
BTJD_REF = 2457000.0
MJD_TO_BTJD = 2400000.5 - BTJD_REF
OBSERVATION = re.compile(r"tess\d{13}-s(\d{4})-(\d{16})-\d{4}-[a-z0-9]+")
# Lightkurve 2.6.0 TessQualityFlags.DEFAULT_BITMASK.
QUALITY_MASK = 17087
SELECTION_VERSION = 2
LOG = logging.getLogger(__name__)
WORKER = local()


def request(method, url, **kwargs):
    if not hasattr(WORKER, "session"):
        WORKER.session = requests.Session()
    for attempt in range(4):
        try:
            response = WORKER.session.request(method, url, timeout=(12, 65), **kwargs)
            response.raise_for_status()
            return response
        except requests.HTTPError as exc:
            if exc.response.status_code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry = exc.response.headers.get("Retry-After", "")
            pause = max(2 ** attempt, int(retry)) if retry.isdecimal() else 2 ** attempt
        except requests.RequestException:
            if attempt == 3:
                raise
            pause = 2 ** attempt
        time.sleep(pause)


def mast_observations(tics):
    columns = "obs_id,target_name,t_exptime,sequence_number,t_min,t_max,t_obs_release"
    filters = [
        {"paramName": "obs_collection", "values": ["TESS"]},
        {"paramName": "provenance_name", "values": ["SPOC"]},
        {"paramName": "target_name", "values": [str(tic) for tic in tics]},
    ]
    page = 1
    result = []
    while True:
        query = {
            "service": "Mast.Caom.Filtered", "params": {"columns": columns, "filters": filters},
            "format": "json", "pagesize": 10000, "page": page,
        }
        for attempt in range(4):
            payload = request("POST", MAST, data={"request": json.dumps(query)}).json()
            if payload.get("status") == "COMPLETE" and isinstance(payload.get("data"), list):
                break
            if attempt == 3:
                raise ValueError(f"MAST metadata query incomplete: {payload.get('msg')}")
            time.sleep(2 ** attempt)
        result.extend(payload["data"])
        if len(payload["data"]) < 10000:
            return result
        page += 1


def nasa_ephemerides(tois):
    identifiers = ",".join(tois)
    query = f"SELECT toi,tid,pl_tranmid,pl_orbper,pl_trandurh FROM toi WHERE toi IN ({identifiers})"
    response = request("GET", NASA, params={"query": query, "format": "csv"})
    reader = csv.DictReader(io.StringIO(response.text))
    if set(reader.fieldnames or ()) != {"toi", "tid", "pl_tranmid", "pl_orbper", "pl_trandurh"}:
        raise ValueError("Unexpected NASA TOI metadata response")
    return list(reader)


def metadata_batches(name, keys, fetch):
    directory = ROOT / "metadata"
    directory.mkdir(exist_ok=True)
    batches = [keys[i:i + 120] for i in range(0, len(keys), 120)]

    def fetch_or_load(batch):
        fingerprint = hashlib.sha256(json.dumps(batch).encode("ascii")).hexdigest()[:16]
        path = directory / f"{name}-{fingerprint}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        rows = fetch(batch)
        atomic_json(path, rows)
        return rows

    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, batch in enumerate(pool.map(fetch_or_load, batches), start=1):
            rows.extend(batch)
            if i % 5 == 0 or i == len(batches):
                LOG.info("%s metadata %d/%d batches, %d records", name, i, len(batches), len(rows))
    return rows


def finite(value):
    if value is None or value == "":
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def single_sector_products(observations):
    by_tic = defaultdict(dict)
    for row in observations:
        match = OBSERVATION.fullmatch(row["obs_id"] or "")
        if finite(row["t_exptime"]) != 120 or match is None:
            continue
        sector, tic = map(int, match.groups())
        start, end = finite(row["t_min"]), finite(row["t_max"])
        if tic != int(row["target_name"]) or sector != int(row["sequence_number"]):
            raise ValueError("MAST observation ID disagrees with its TIC or sector")
        if start is None or end is None or start >= end:
            continue
        release = finite(row.get("t_obs_release"))
        release_btjd = release + MJD_TO_BTJD if release is not None and release >= start else None
        product = {
            "tic": tic, "sector": sector, "filename": row["obs_id"] + "_lc.fits",
            "start_btjd": start + MJD_TO_BTJD, "end_btjd": end + MJD_TO_BTJD,
            "public_release_btjd": release_btjd,
        }
        current = by_tic[tic].get(sector)
        if current is None or product["filename"] > current["filename"]:
            by_tic[tic][sector] = product
    return by_tic


def predicted_transits(start, end, epoch, period, duration_hours):
    margin = duration_hours / 48
    if period is None:
        return int(start + margin <= epoch <= end - margin)
    first = math.ceil((start + margin - epoch) / period)
    last = math.floor((end - margin - epoch) / period)
    return max(0, last - first + 1)


def select_product(products, epoch, period, duration):
    def score(product):
        start, end = product["start_btjd"], product["end_btjd"]
        events = predicted_transits(start, end, epoch, period, duration)
        return events, end - start, -product["sector"]

    chosen = max(products, key=score)
    return chosen, score(chosen)[0]


def plan(benchmark):
    if MANIFEST.exists():
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if manifest["dataset_sha256"] != benchmark.manifest["dataset_sha256"]:
            raise ValueError("TESS manifest belongs to a different labelled catalogue")
        if manifest.get("selection_version") == SELECTION_VERSION:
            return manifest
    # Ticket 07 uses the same labelled CSV as the historical transfer check.
    if Path(TESS_CATALOGUE).resolve() != (BACKEND.parent / "validation/data/validation_dataset.csv").resolve():
        raise ValueError("Unexpected labelled catalogue used by the historical transfer check")
    data = benchmark.data
    observations = metadata_batches("mast-tess-v1", sorted(set(map(int, data["tid"]))), mast_observations)
    mast_products = single_sector_products(observations)
    tois = sorted({f"{toi:.2f}" for toi in data["toi"]})
    epochs = metadata_batches("nasa-toi-v1", tois, nasa_ephemerides)
    lookup = {(f"{float(row['toi']):.2f}", int(row["tid"])): row for row in epochs}
    records = []
    for i, row in enumerate(data.itertuples()):
        tic, toi = int(row.tid), f"{row.toi:.2f}"
        available = list(mast_products[tic].values())
        record = {
            "index": i, "tic": tic, "toi": toi, "label": row.tfopwg_disp,
            "creation_year": str(row.toi_created)[:4] if pd.notna(row.toi_created) else "unknown",
            "tmag": finite(row.st_tmag), "n_sector_options": len(available),
        }
        if not available:
            record["reason"] = "no_single_sector_120s_spoc_product"
        else:
            metadata = lookup.get((toi, tic), {})
            epoch = finite(metadata.get("pl_tranmid"))
            period = finite(metadata.get("pl_orbper")) or finite(row.pl_orbper)
            duration = finite(metadata.get("pl_trandurh")) or finite(row.pl_trandurh)
            if epoch is None or epoch < BTJD_REF or not duration or duration <= 0:
                record["reason"] = "missing_usable_toi_ephemeris"
            else:
                epoch -= BTJD_REF
                period = period if period is not None and period > 0 else None
                product, events = select_product(available, epoch, period, duration)
                record.update(product=product, predicted_transits=events, epoch_btjd=epoch,
                              period_days=period, duration_hours=duration)
        records.append(record)
    manifest = {
        "dataset_sha256": benchmark.manifest["dataset_sha256"],
        "selection_version": SELECTION_VERSION,
        "metadata_captured_at": datetime.now(timezone.utc).isoformat(),
        "sector_rule": "Maximum complete ephemeris transit windows inside MAST bounds, then longer span, then earlier sector. Without a period, count the single published transit only.",
        "records": records,
    }
    atomic_json(MANIFEST, manifest)
    return manifest


def product_path(product):
    return ROOT / "curves" / (product["filename"].removesuffix(".fits") + ".npz")


def read_fits(content, product):
    with fits.open(io.BytesIO(content), memmap=False) as hdus:
        header = hdus[0].header
        if int(header["TICID"]) != product["tic"] or int(header["SECTOR"]) != product["sector"]:
            raise ValueError("FITS TIC or sector differs from the selected product")
        curve = hdus["LIGHTCURVE"]
        reference = curve.header["BJDREFI"] + curve.header["BJDREFF"] - BTJD_REF
        cadence = curve.header.get("TIMEDEL")
        if cadence is not None and not 1.9 <= float(cadence) * 1440 <= 2.1:
            raise ValueError("FITS metadata does not match two-minute cadence")
        t = np.asarray(curve.data["TIME"], dtype=np.float64) + reference
        f = np.asarray(curve.data["PDCSAP_FLUX"], dtype=np.float64)
        good = np.isfinite(t) & np.isfinite(f) & ((curve.data["QUALITY"] & QUALITY_MASK) == 0)
    t, ix = np.unique(t[good], return_index=True)
    flux = f[good][ix]
    if len(t) < 100 or not 1.9 <= float(np.median(np.diff(t))) * 1440 <= 2.1:
        raise ValueError("Fewer than 100 usable native samples or unverified two-minute cadence")
    level = float(np.median(flux))
    if level <= 0:
        raise ValueError("Nonpositive median PDCSAP flux")
    return t, flux / level


def download_product(product):
    path = product_path(product)
    if path.is_file():
        return "cached"
    tic = f"{product['tic']:016d}"
    folder = "/".join(tic[i:i + 4] for i in range(0, 16, 4))
    url = f"{AWS}/s{product['sector']:04d}/{folder}/{product['filename']}"
    try:
        response = request("GET", url)
    except requests.HTTPError as exc:
        if exc.response.status_code not in (403, 404):
            raise
        response = request("GET", MAST_FILE, params={"uri": "mast:TESS/product/" + product["filename"]})
    content = response.content
    t, f = read_fits(content, product)
    atomic_npz(path, time=t, flux=f, tic=product["tic"], sector=product["sector"],
               archive_bytes=len(content), fits_sha256=hashlib.sha256(content).hexdigest())
    return "downloaded"


def download(products, workers):
    failures = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(download_product, product): name for name, product in products.items()}
        for i, job in enumerate(as_completed(jobs), 1):
            try:
                job.result()
            except (requests.RequestException, ValueError, OSError, KeyError) as exc:
                failures[jobs[job]] = f"{type(exc).__name__}: {exc}"
                LOG.warning("%s: %s", jobs[job], failures[jobs[job]])
            if i % 100 == 0 or i == len(jobs):
                LOG.info("TESS products checked %d/%d, failures %d", i, len(jobs), len(failures))
    return failures


def group_counts(records, available, field):
    result = defaultdict(lambda: {"total": 0, "with_data": 0, "without_data": 0})
    for row, has_data in zip(records, available, strict=True):
        counts = result[row[field]]
        counts["total"] += 1
        counts["with_data" if has_data else "without_data"] += 1
    for counts in result.values():
        counts["coverage"] = counts["with_data"] / counts["total"]
    return dict(sorted(result.items()))


def coverage(manifest, products, failures):
    verified = set()
    transfer_bytes = cache_bytes = 0
    for name, product in products.items():
        path = product_path(product)
        if not path.is_file():
            continue
        with np.load(path, allow_pickle=False) as curve:
            t, f = curve["time"], curve["flux"]
            if (int(curve["tic"]) != product["tic"] or int(curve["sector"]) != product["sector"]
                    or t.shape != f.shape or len(t) < 100 or not np.isfinite(t).all()
                    or not np.isfinite(f).all() or np.any(np.diff(t) <= 0)):
                raise ValueError(f"Invalid cached light curve: {path}")
            transfer_bytes += int(curve["archive_bytes"])
        cache_bytes += path.stat().st_size
        verified.add(name)

    rows = manifest["records"]
    available = [row.get("product", {}).get("filename") in verified for row in rows]
    missing, reasons, mags = [], Counter(), defaultdict(list)
    for row, has_data in zip(rows, available, strict=True):
        if row["tmag"] is not None:
            mags["with_data" if has_data else "without_data"].append(row["tmag"])
        if not has_data:
            name = row.get("product", {}).get("filename")
            reason = row.get("reason", "selected_product_not_cached")
            missing.append({"toi": row["toi"], "tic": row["tic"], "label": row["label"],
                            "year": row["creation_year"], "reason": reason, "error": failures.get(name)})
            reasons[reason] += 1
    return {
        "dataset_sha256": manifest["dataset_sha256"], "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "metadata_captured_at": manifest["metadata_captured_at"], "selection_rule": manifest["sector_rule"],
        "n_labelled_tois": len(rows), "n_labelled_tics": len({row["tic"] for row in rows}),
        "n_with_data": sum(available), "n_without_data": len(missing), "coverage": sum(available) / len(rows),
        "n_tics_with_data": len({row["tic"] for row, ok in zip(rows, available, strict=True) if ok}),
        "n_unique_products": len(verified), "n_selected_products": len(products),
        "n_selected_zero_predicted_transits": sum(row.get("predicted_transits") == 0 for row in rows),
        "n_with_data_without_period": sum(
            ok and row["period_days"] is None for row, ok in zip(rows, available, strict=True)
        ),
        "n_products_with_known_public_release": sum(p["public_release_btjd"] is not None for p in products.values()),
        "fits_transfer_bytes": transfer_bytes, "native_array_cache_bytes": cache_bytes,
        "by_label": group_counts(rows, available, "label"),
        "by_creation_year": group_counts(rows, available, "creation_year"),
        "median_tmag": {group: {"n": len(values), "median": float(np.median(values))}
                        for group, values in mags.items()},
        "missing_reasons": dict(reasons), "missing_tois": missing,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=24, choices=range(1, 41), metavar="1–40")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--coverage-only", action="store_true")
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "curves").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.StreamHandler(), logging.FileHandler(ROOT / "acquisition.log", encoding="utf-8"),
    ])
    if args.coverage_only and not MANIFEST.exists():
        parser.error("--coverage-only requires a local manifest")
    manifest = plan(Benchmark())
    products = {row["product"]["filename"]: row["product"] for row in manifest["records"] if "product" in row}
    LOG.info("%d selected TIC-sector products for %d labelled TOIs", len(products), len(manifest["records"]))
    if args.plan_only:
        return 0
    failures_path = ROOT / "download_failures.json"
    if args.coverage_only:
        failures = json.loads(failures_path.read_text(encoding="utf-8")) if failures_path.exists() else {}
    else:
        failures = download(products, args.workers)
        atomic_json(failures_path, failures)
    report = coverage(manifest, products, failures)
    atomic_json(REPORT, report)
    LOG.info("Verified TESS coverage %d/%d TOIs", report["n_with_data"], report["n_labelled_tois"])
    return int(report["n_unique_products"] < report["n_selected_products"])


if __name__ == "__main__":
    raise SystemExit(main())
