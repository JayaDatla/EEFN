"""
Download sky finder-chart data for every target in the database: the NEWEST covering cutout (Legacy Surveys DR10,
SkyMapper, DECaPS or Pan-STARRS1) plus DSS2 as an all-sky fallback (CDS hips2fits)
and Gaia DR3 neighbours (G < 19) within 150 arcsec (ESA Gaia archive). Resumable (skips what is cached) and polite
(a few workers, retries, a pause between requests). Files go to backend/data/sky_cache/ (the set is committed to the repository).

    python validation/scripts/fetch_sky_images.py [--workers 3] [--limit N] [--tic 123456789] [--check]

Rough size: 2 images of ~25-35 KB plus a ~25-65 KB neighbour file per target, about 50-100 MB for the whole
database. Time: about 15-20 s per target per worker. Acknowledgements are in app/science/sky.py.
"""
import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, BACKEND)

from app.db.models import HostStar, ExoplanetCandidate  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.science import sky  # noqa: E402


def targets(only_tic=None, limit=None):
    db = SessionLocal()
    try:
        seen, out = set(), []
        for cand in db.query(ExoplanetCandidate).order_by(ExoplanetCandidate.toi_id).all():
            if cand.tic_id is None or cand.tic_id in seen:
                continue
            if only_tic and cand.tic_id != only_tic:
                continue
            host = db.query(HostStar).filter(HostStar.id == cand.host_id).first()
            if host is None or host.ra is None or host.dec is None:
                continue
            seen.add(cand.tic_id)
            out.append((cand.tic_id, host.ra, host.dec))
        return out[:limit] if limit else out
    finally:
        db.close()


def complete(tic, dec):
    return sky.is_complete(tic, dec)


def all_candidates():
    """(toi_id, tic_id, dec) for EVERY candidate, so the check covers each TOI and not just each star."""
    db = SessionLocal()
    try:
        hosts = {h.id: h for h in db.query(HostStar).all()}
        out = []
        for cand in db.query(ExoplanetCandidate).order_by(ExoplanetCandidate.toi_id).all():
            h = hosts.get(cand.host_id)
            out.append((cand.toi_id, cand.tic_id, h.dec if h is not None and h.dec is not None else 0.0))
        return out
    finally:
        db.close()


def print_coverage():
    rep = sky.coverage_report(all_candidates())
    print(f"{rep['with_image']}/{rep['n_candidates']} candidates have an image; latest survey: {rep['latest_survey_counts']}")
    for key in ("missing_image", "newest_search_unfinished", "missing_gaia_neighbours"):
        print(f"  {key}: {len(rep[key])}" + (f" -> {rep[key][:20]}" if rep[key] else ""))
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--tic", type=int, default=None)
    ap.add_argument("--check", action="store_true", help="only report coverage for every TOI, download nothing")
    args = ap.parse_args()
    if args.check:
        print_coverage()
        return

    todo = [t for t in targets(args.tic, args.limit) if not complete(t[0], t[2])]
    print(f"{len(todo)} targets to download (cache: {sky.CACHE_DIR})", flush=True)
    done = failed = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = {ex.submit(sky.fetch_all, tic, ra, dec): tic for tic, ra, dec in todo}
        for fut in as_completed(futures):
            res = fut.result()
            if res["errors"]:
                failed += 1
                print(f"TIC {res['tic_id']}: {res['errors']}", flush=True)
            else:
                done += 1
            n = done + failed
            if n % 20 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)} done, {failed} with errors, {time.time() - t0:.0f}s", flush=True)
    print(f"finished: {done} complete, {failed} with errors (re-run to retry the failures)")
    print_coverage()


if __name__ == "__main__":
    main()
