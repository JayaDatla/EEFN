"""Resolve exact Gaia DR3 IDs, then cache neighbour cones for labelled TIC IDs."""

import argparse
import csv
import hashlib
import io
import json
import logging
import math
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import requests

BACKEND = Path(__file__).resolve().parents[2]
DATASET = BACKEND.parent / "validation" / "data" / "validation_dataset.csv"
LIVE_CACHE = BACKEND / "data" / "sky_cache"
LOCAL = BACKEND / "data" / "ml"
NEIGHBOURS = LOCAL / "neighbours"
IDENTITIES = LOCAL / "labelled_gaia_ids.json"
REPORT = BACKEND / "app" / "ml" / "vet" / "neighbours_coverage.json"
TAP = "https://gea.esac.esa.int/tap-server/tap/sync"
LABELS = {"CP", "KP", "FP", "FA"}
SEARCH_RADIUS_ARCSEC = 180
ID_WINDOW = 4096
MAX_ROWS = 100000
LOG = logging.getLogger(__name__)


def load_targets(path=DATASET):
    targets = defaultdict(list)
    with Path(path).open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["tfopwg_disp"] in LABELS:
                targets[int(row["tid"])].append(row)
    return dict(targets)


def dataset_hash():
    return hashlib.sha256(DATASET.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def coordinate(row):
    return float(row["ra"]), float(row["dec"])


def separation(ra1, dec1, ra2, dec2):
    """Great-circle separation in arcseconds, including across RA=0."""
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    h = math.sin((d2 - d1) / 2) ** 2
    h += math.cos(d1) * math.cos(d2) * math.sin((r2 - r1) / 2) ** 2
    return math.degrees(2 * math.asin(math.sqrt(min(1.0, h)))) * 3600


def optional_float(value):
    return float(value) if value else None


def rounded_id(row):
    return int(Decimal(row["source_id"]))


def validate_identity(rows, gaia_sources):
    """Accept a unique Gaia DR3 row consistent with stored ID, G, parallax and sky position."""
    witnesses = [row for row in rows if row["source_id"] and row["Gmag"]]
    if not witnesses:
        return {"source_id": None, "status": "no_csv_evidence"}
    candidates = set()
    for source in gaia_sources:
        exact_id = int(source["source_id"])
        g = optional_float(source["phot_g_mean_mag"])
        parallax = optional_float(source["parallax"])
        if g is None:
            continue
        for row in witnesses:
            if abs(exact_id - rounded_id(row)) > ID_WINDOW or abs(g - float(row["Gmag"])) > 0.000002:
                continue
            if row["Plx"] and (parallax is None or abs(parallax - float(row["Plx"])) > 0.00051):
                continue
            if separation(*coordinate(row), *coordinate(source)) <= SEARCH_RADIUS_ARCSEC:
                candidates.add(str(exact_id))
    if len(candidates) == 1:
        return {"source_id": candidates.pop(), "status": "verified"}
    return {"source_id": None, "status": "ambiguous" if candidates else "no_confirmed_candidate"}


def batches(items, size):
    items = list(items)
    return [items[i:i + size] for i in range(0, len(items), size)]


def tap_csv(query, fields):
    form = {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv",
            "QUERY": query, "MAXREC": str(MAX_ROWS)}
    for attempt in range(3):
        time.sleep(0.5 if attempt == 0 else 3 * (2 ** attempt))
        try:
            response = requests.post(TAP, data=form, timeout=(15, 105))
            response.raise_for_status()
            reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
            if not reader.fieldnames or set(reader.fieldnames) != set(fields):
                raise ValueError("Unexpected TAP result: " + response.text[:400])
            rows = list(reader)
            if len(rows) >= MAX_ROWS or any(None in row or None in row.values() for row in rows):
                raise ValueError("TAP result is truncated or malformed")
            return rows
        except requests.HTTPError as exc:
            if response.status_code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"TAP HTTP {response.status_code}: {response.text[:400]}") from exc
        except requests.RequestException:
            if attempt == 2:
                raise
        LOG.warning("Retrying TAP request, attempt %d", attempt + 2)


def atomic_json(path, payload, *, indent=None):
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(payload, file, indent=indent, allow_nan=False)
        file.write("\n")
    temporary.replace(path)


def identity_batch(batch, targets):
    ids = {
        rounded_id(row) for tid in batch for row in targets[tid]
        if row["source_id"] and row["Gmag"]
    }
    records = []
    if ids:
        limits = " OR ".join(f"source_id BETWEEN {i - ID_WINDOW} AND {i + ID_WINDOW}" for i in sorted(ids))
        fields = ("source_id", "ra", "dec", "phot_g_mean_mag", "parallax")
        query = f"SELECT {','.join(fields)} FROM gaiadr3.gaia_source WHERE {limits}"
        records = tap_csv(query, fields)
    return {str(tid): validate_identity(targets[tid], records) for tid in batch}


def read_identity_checkpoint(digest):
    document = {"dataset_sha256": digest, "tap_source": TAP, "targets": {}}
    if IDENTITIES.exists():
        document = json.loads(IDENTITIES.read_text(encoding="utf-8"))
        if document["dataset_sha256"] != digest or document["tap_source"] != TAP:
            raise ValueError("The saved Gaia ID lookup uses a different dataset or TAP source")
    return document


def run_batches(batch_list, worker, on_result, workers):
    failures = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(worker, batch): batch for batch in batch_list}
        for future in as_completed(futures):
            batch = futures[future]
            try:
                result = future.result()
            except (RuntimeError, ValueError, requests.RequestException) as exc:
                LOG.error("TAP batch first TIC %s (%s stars) failed: %s", batch[0], len(batch), exc)
                failures += len(batch)
                continue
            on_result(result)
    return failures


def resolve_ids(targets, document, workers):
    ids = document["targets"]
    pending = [tid for tid in targets if str(tid) not in ids]

    def save(resolved):
        ids.update(resolved)
        atomic_json(IDENTITIES, document)
        LOG.info("Identity lookup checkpoint: %s / %s stars", len(ids), len(targets))

    return run_batches(batches(pending, 96), lambda batch: identity_batch(batch, targets), save, workers)


def build_payload(tid, position, records, exact_id):
    ra, dec = position
    sources = []
    for row in records:
        source_ra, source_dec = coordinate(row)
        source_id = str(int(row["source_id"]))
        g = float(row["phot_g_mean_mag"])
        sep_arcsec = separation(ra, dec, source_ra, source_dec)
        if g >= 19 or sep_arcsec > SEARCH_RADIUS_ARCSEC + 1e-6:
            raise ValueError(f"TAP returned a source outside the requested cuts for TIC {tid}")
        sources.append({
            "source_id": source_id, "ra": source_ra, "dec": source_dec, "g": g,
            "parallax": optional_float(row["parallax"]), "pmra": optional_float(row["pmra"]),
            "pmdec": optional_float(row["pmdec"]), "sep_arcsec": round(sep_arcsec, 2),
            "is_target": source_id == exact_id,
        })
    sources.sort(key=lambda source: source["sep_arcsec"])
    return {
        "tic_id": tid, "ra": ra, "dec": dec, "epoch": "J2016.0 (Gaia DR3)",
        "radius_arcsec": SEARCH_RADIUS_ARCSEC,
        "queried_at": datetime.now(timezone.utc).isoformat(),
        "n_sources": len(sources), "verified_gaia_source_id": exact_id,
        "target_source_id": exact_id if any(s["is_target"] for s in sources) else None,
        "sources": sources,
    }


def neighbour_batch(batch, targets, ids):
    positions = {tid: coordinate(targets[tid][0]) for tid in batch}
    fields = ("tid", "source_id", "ra", "dec", "phot_g_mean_mag", "parallax", "pmra", "pmdec")
    columns = "g.source_id,g.ra,g.dec,g.phot_g_mean_mag,g.parallax,g.pmra,g.pmdec"
    radius = SEARCH_RADIUS_ARCSEC / 3600
    # Bundle independent literal cones to avoid one network round trip per TIC.
    query = " UNION ALL ".join(
        f"SELECT {tid} AS tid,{columns} FROM gaiadr3.gaia_source AS g "
        f"WHERE g.phot_g_mean_mag < 19 AND "
        f"1=CONTAINS(POINT('ICRS',g.ra,g.dec),CIRCLE('ICRS',{ra},{dec},{radius}))"
        for tid, (ra, dec) in positions.items()
    )
    records = tap_csv(query, fields)
    rows = {tid: [] for tid in batch}
    for record in records:
        tid = int(record["tid"])
        if tid not in rows:
            raise ValueError(f"Unexpected TIC {tid} in TAP result")
        rows[tid].append(record)
    return [build_payload(tid, positions[tid], rows[tid], ids[str(tid)]["source_id"]) for tid in batch]


def cached_file(tid):
    current = LIVE_CACHE / str(tid) / "neighbours.json"
    return current if current.is_file() else NEIGHBOURS / f"{tid}.json"


def read_cached_payload(tid, path):
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["tic_id"] != tid or payload["n_sources"] != len(payload["sources"]):
            raise ValueError("Incorrect TIC or source count")
        return payload
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if path.exists():
            LOG.warning("Could not validate cache for TIC %s: %s", tid, exc)
        return None


def coverage(targets, document):
    ids = document["targets"]
    counts = Counter()
    missing, no_new_match, no_identity = [], [], []
    for tid in sorted(targets):
        path = cached_file(tid)
        identity = ids.get(str(tid), {})
        counts[f"identity_{identity.get('status', 'not_checked')}"] += 1
        if not identity.get("source_id"):
            no_identity.append(tid)
        payload = read_cached_payload(tid, path)
        if payload is None:
            missing.append(tid)
            continue
        kind = "live" if path.parent != NEIGHBOURS else "downloaded"
        counts[f"{kind}_files"] += 1
        if payload["target_source_id"] is not None:
            counts[f"{kind}_with_target_match"] += 1
            if payload["target_source_id"] == identity.get("source_id"):
                counts[f"{kind}_agree_with_verified_id"] += 1
        elif kind == "downloaded":
            no_new_match.append(tid)
        if kind == "downloaded":
            counts["downloaded_json_bytes"] += path.stat().st_size
    return {
        "dataset_sha256": document["dataset_sha256"], "tap_source": TAP,
        "search_radius_arcsec": SEARCH_RADIUS_ARCSEC, "gaia_g_limit_exclusive": 19,
        "n_labelled_stars": len(targets), "n_with_neighbours": len(targets) - len(missing),
        "n_with_target_match": counts["live_with_target_match"] + counts["downloaded_with_target_match"],
        "coverage_fraction": 1 - len(missing) / len(targets),
        "counts": dict(counts), "missing_tic_ids": missing,
        "downloaded_without_target_match": no_new_match, "tic_ids_without_verified_id": no_identity,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ids-only", action="store_true", help="Verify archive IDs before downloading cones")
    mode.add_argument("--coverage-only", action="store_true", help="Verify the local cache without TAP requests")
    parser.add_argument("--workers", type=int, choices=(3, 4), default=3)
    parser.add_argument("--batch-size", type=int, choices=range(1, 49), metavar="1–48", default=32)
    args = parser.parse_args()
    NEIGHBOURS.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(LOCAL / "gaia_neighbours.log", encoding="utf-8")],
    )
    targets = load_targets()
    document = read_identity_checkpoint(dataset_hash())
    ids = document["targets"]
    if args.ids_only:
        failures = resolve_ids(targets, document, args.workers)
        LOG.info("ID status: %s", dict(Counter(item["status"] for item in ids.values())))
        return int(bool(failures))

    failures = 0
    if not args.coverage_only:
        current = coverage(targets, document)
        pending = current["missing_tic_ids"]
        if any(str(tid) not in ids for tid in pending):
            parser.error("Run --ids-only and complete the archive ID lookup before fetching cones")
        LOG.info("Cone download: %s missing stars", len(pending))
        completed = 0

        def save(payloads):
            nonlocal completed
            for payload in payloads:
                path = NEIGHBOURS / f"{payload['tic_id']}.json"
                atomic_json(path, payload)
            completed += len(payloads)
            if len(payloads) > 1 or completed % 25 == 0 or completed == len(pending):
                LOG.info("Downloaded %s / %s pending fields", completed, len(pending))

        failures = run_batches(batches(pending, args.batch_size),
                               lambda batch: neighbour_batch(batch, targets, ids), save, args.workers)

    report = coverage(targets, document)
    atomic_json(REPORT, report, indent=2)
    LOG.info("Neighbour coverage: %s / %s, %.2f%%; %s target matches",
             report["n_with_neighbours"], report["n_labelled_stars"],
             100 * report["coverage_fraction"], report["n_with_target_match"])
    return int(bool(failures or report["coverage_fraction"] < 0.95))


if __name__ == "__main__":
    raise SystemExit(main())
