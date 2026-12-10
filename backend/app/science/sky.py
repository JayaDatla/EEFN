"""
Sky finder-chart data for a target: survey cutouts plus the Gaia neighbours around it, cached on disk.

Why: TESS pixels are 21 arcsec wide, so a neighbouring star can sit inside a target's photometric aperture and
produce the signal. Observers want to see the field. This module downloads and caches, per TIC target:
  * a 5 arcmin colour cutout from the NEWEST survey that covers the target (DESI Legacy Surveys DR10, SkyMapper,
    DECaPS or Pan-STARRS1, in that order) plus DSS2 (all sky, older) as a fallback and for comparison, via the
    CDS hips2fits service. A survey with no coverage returns a blank image, which is detected and never shown;
  * the Gaia DR3 sources brighter than G=19 within 150 arcsec, via the ESA Gaia archive TAP service.
Nothing is generated or invented: a missing file means "not downloaded yet", and the API says so.

Limits stated to the user: Gaia positions are epoch J2016.0 while DSS2 images are decades older and PS1 about
2012, so a star with a large proper motion appears displaced from its overlay marker. The overlay shows the
21 arcsec TESS pixel scale only; the real photometric aperture differs for every target and sector.

Acknowledgements: DSS2 images (STScI/NASA, Palomar/ROE/AAO), Pan-STARRS1 Surveys (PS1 Science Consortium),
hips2fits (CDS, Strasbourg); Gaia DR3 (ESA/Gaia/DPAC) via the ESA Gaia archive.
"""
import io
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import requests

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_DIR = os.environ.get("EEFN_SKY_CACHE", os.path.join(BACKEND, "data", "sky_cache"))

HIPS2FITS = "https://alasky.cds.unistra.fr/hips-image-services/hips2fits"
GAIA_TAP = "https://gea.esac.esa.int/tap-server/tap/sync"
USER_AGENT = "EEFN-student-project (open source; https://github.com/JayaDatla/EEFN)"

# Newest first. "Latest" for a target is the first survey in this order that actually covers it. A survey with no
# coverage returns a blank white image rather than an error, so every download is checked for blankness.
# min_dec/max_dec are only hints that save pointless requests; the blank check is what decides.
SURVEYS = {
    "ls": {"hips": "CDS/P/DESI-Legacy-Surveys/DR10/color", "label": "DESI Legacy Surveys DR10 (about 2014-2021)",
           "min_dec": -90.0, "max_dec": 90.0, "short": "Legacy"},
    "skymapper": {"hips": "CDS/P/skymapper-color-IRG", "label": "SkyMapper DR4 (about 2014-2019)",
                  "min_dec": -90.0, "max_dec": 5.0, "short": "SkyMapper"},
    "decaps": {"hips": "CDS/P/DECaPS/DR2/color", "label": "DECaPS2 (about 2014-2019, southern Galactic plane)",
               "min_dec": -90.0, "max_dec": 0.0, "short": "DECaPS"},
    "ps1": {"hips": "CDS/P/PanSTARRS/DR1/color-z-zg-g", "label": "Pan-STARRS1 DR1 z/i/g (about 2010-2014)",
            "min_dec": -30.0, "max_dec": 90.0, "short": "Pan-STARRS"},
    "dss2": {"hips": "CDS/P/DSS2/color", "label": "DSS2 colour (about 1950-1990s), all sky",
             "min_dec": -90.0, "max_dec": 90.0, "short": "DSS2"},
}
FALLBACK = "dss2"                      # all-sky: every target gets at least this
RECENT = [k for k in SURVEYS if k != FALLBACK]   # newest first
FOV_ARCMIN = 5.0
IMAGE_PX = 400
SCALE_ARCSEC_PER_PX = FOV_ARCMIN * 60.0 / IMAGE_PX     # 0.75
TESS_PIXEL_ARCSEC = 21.0
NEIGHBOUR_RADIUS_ARCSEC = 150.0
_HEADERS = {"User-Agent": USER_AGENT}


def _dir(tic_id: int) -> str:
    return os.path.join(CACHE_DIR, str(int(tic_id)))


def image_path(tic_id: int, survey: str) -> str:
    return os.path.join(_dir(tic_id), f"{survey}.jpg")


def meta_path(tic_id: int) -> str:
    return os.path.join(_dir(tic_id), "neighbours.json")


def survey_available(survey: str, dec_deg: float) -> bool:
    """Whether a survey MIGHT cover this declination (a hint; the blank-image check decides)."""
    s = SURVEYS.get(survey)
    return bool(s) and s["min_dec"] <= dec_deg <= s["max_dec"]


def none_path(tic_id: int, survey: str) -> str:
    """Marker meaning 'asked this survey, it has no coverage here', so it is not asked again."""
    return os.path.join(_dir(tic_id), f"{survey}.none")


def is_blank(jpeg_bytes: bytes) -> bool:
    """True for the flat white image hips2fits returns outside a survey's footprint (or any flat image)."""
    from PIL import Image, ImageStat
    im = Image.open(io.BytesIO(jpeg_bytes)).convert("L")
    st = ImageStat.Stat(im)
    return st.stddev[0] < 2.0 or st.mean[0] > 250.0


def _atomic_write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def fetch_image(tic_id: int, ra: float, dec: float, survey: str, timeout: float = 90.0) -> str:
    """Download one cutout unless already decided. Returns 'cached', 'downloaded', 'none' (no coverage; marked)
    or 'skipped' (declination outside the survey's hint range)."""
    if not survey_available(survey, dec):
        return "skipped"
    path = image_path(tic_id, survey)
    if os.path.exists(path):
        return "cached"
    if os.path.exists(none_path(tic_id, survey)):
        return "none"
    r = requests.get(HIPS2FITS, headers=_HEADERS, timeout=timeout, params={
        "hips": SURVEYS[survey]["hips"], "width": IMAGE_PX, "height": IMAGE_PX, "fov": FOV_ARCMIN / 60.0,
        "projection": "TAN", "coordsys": "icrs", "ra": ra, "dec": dec, "format": "jpg"})
    r.raise_for_status()
    if not r.headers.get("content-type", "").startswith("image/") or len(r.content) < 1000:
        raise ValueError(f"unexpected hips2fits response ({r.headers.get('content-type')}, {len(r.content)} bytes)")
    if is_blank(r.content):
        _atomic_write(none_path(tic_id, survey), b"no coverage")
        return "none"
    _atomic_write(path, r.content)
    return "downloaded"


def latest_survey(tic_id: int) -> Optional[str]:
    """The newest cached survey for this target, or None if it has no image at all."""
    for key in SURVEYS:
        if os.path.exists(image_path(tic_id, key)):
            return key
    return None


def is_complete(tic_id: int, dec: float) -> bool:
    """True when the search for the newest covering survey is finished, DSS2 and the neighbours are cached.
    Walks newest-first: a cached image ends the search, a 'none' marker moves on, anything else is unfinished."""
    if not os.path.exists(meta_path(tic_id)) or not os.path.exists(image_path(tic_id, FALLBACK)):
        return False
    for key in RECENT:
        if not survey_available(key, dec):
            continue
        if os.path.exists(image_path(tic_id, key)):
            return True
        if not os.path.exists(none_path(tic_id, key)):
            return False
    return True


def _sep_arcsec(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    dra = (ra2 - ra1) * math.cos(math.radians((dec1 + dec2) / 2.0))
    return math.hypot(dra, dec2 - dec1) * 3600.0


def fetch_neighbours(tic_id: int, ra: float, dec: float, timeout: float = 90.0) -> Dict[str, Any]:
    """Gaia DR3 sources brighter than G=19 within NEIGHBOUR_RADIUS_ARCSEC, cached as JSON. The nearest source within 3 arcsec of
    the given position is marked as the target."""
    path = meta_path(tic_id)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    rad = NEIGHBOUR_RADIUS_ARCSEC / 3600.0
    adql = ("SELECT TOP 400 source_id, ra, dec, phot_g_mean_mag, parallax, pmra, pmdec FROM gaiadr3.gaia_source "
            f"WHERE 1=CONTAINS(POINT('ICRS', ra, dec), CIRCLE('ICRS', {ra}, {dec}, {rad})) "
            "AND phot_g_mean_mag < 19 ORDER BY phot_g_mean_mag")
    r = requests.post(GAIA_TAP, headers=_HEADERS, timeout=timeout,
                      data={"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "json", "QUERY": adql})
    r.raise_for_status()
    payload = r.json()
    cols = [m["name"] for m in payload["metadata"]]
    sources = []
    for row in payload["data"]:
        d = dict(zip(cols, row))
        if d.get("ra") is None or d.get("dec") is None:
            continue
        sources.append({
            "source_id": str(d["source_id"]), "ra": d["ra"], "dec": d["dec"], "g": d.get("phot_g_mean_mag"),
            "parallax": d.get("parallax"), "pmra": d.get("pmra"), "pmdec": d.get("pmdec"),
            "sep_arcsec": round(_sep_arcsec(ra, dec, d["ra"], d["dec"]), 2),
        })
    sources.sort(key=lambda s: s["sep_arcsec"])
    target_id = sources[0]["source_id"] if sources and sources[0]["sep_arcsec"] <= 3.0 else None
    for s in sources:
        s["is_target"] = s["source_id"] == target_id
    meta = {
        "tic_id": int(tic_id), "ra": ra, "dec": dec, "epoch": "J2016.0 (Gaia DR3)",
        "radius_arcsec": NEIGHBOUR_RADIUS_ARCSEC, "queried_at": datetime.now(timezone.utc).isoformat(),
        "n_sources": len(sources), "target_source_id": target_id, "sources": sources,
    }
    _atomic_write(path, json.dumps(meta).encode("utf-8"))
    return meta


def _with_retries(fn, retries: int, pause: float):
    for attempt in range(retries + 1):
        try:
            return fn(), None
        except Exception as e:  # network or service error: retry, then report; never fake an image
            if attempt == retries:
                return None, type(e).__name__
            time.sleep(pause * (attempt + 1))


def fetch_all(tic_id: int, ra: float, dec: float, retries: int = 2, pause: float = 2.0) -> Dict[str, Any]:
    """Find and download the newest covering survey (newest first, stopping at the first real image), then the
    all-sky DSS2 fallback and the Gaia neighbours. Returns what happened per survey."""
    out: Dict[str, Any] = {"tic_id": int(tic_id), "images": {}, "latest": None, "neighbours": False, "errors": []}
    for survey in RECENT:
        status, err = _with_retries(lambda sv=survey: fetch_image(tic_id, ra, dec, sv), retries, pause)
        if err:
            out["errors"].append(f"{survey}: {err}")
            break          # do not skip a failed newer survey and silently settle for an older one
        out["images"][survey] = status
        if status in ("cached", "downloaded"):
            break
    status, err = _with_retries(lambda: fetch_image(tic_id, ra, dec, FALLBACK), retries, pause)
    if err:
        out["errors"].append(f"{FALLBACK}: {err}")
    else:
        out["images"][FALLBACK] = status
    _, err = _with_retries(lambda: fetch_neighbours(tic_id, ra, dec), retries, pause)
    if err:
        out["errors"].append(f"gaia: {err}")
    else:
        out["neighbours"] = True
    out["latest"] = latest_survey(tic_id)
    return out


def sky_info(tic_id: int, ra: float, dec: float) -> Dict[str, Any]:
    """What is cached for this target (no network). Image URLs are relative API paths. `latest` is the newest
    survey with a real image (None if nothing is downloaded yet)."""
    surveys = {}
    for key, s in SURVEYS.items():
        entry: Dict[str, Any] = {"label": s["label"], "short": s["short"]}
        if os.path.exists(image_path(tic_id, key)):
            entry.update(available=True, url=f"/api/v1/sky/{int(tic_id)}/{key}.jpg", reason=None)
        elif os.path.exists(none_path(tic_id, key)):
            entry.update(available=False, url=None, reason="no coverage at this position")
        elif not survey_available(key, dec):
            entry.update(available=False, url=None, reason=f"survey does not cover Dec {dec:.1f}")
        else:
            entry.update(available=False, url=None, reason="not downloaded yet")
        surveys[key] = entry
    neighbours = None
    if os.path.exists(meta_path(tic_id)):
        with open(meta_path(tic_id), encoding="utf-8") as f:
            neighbours = json.load(f)
    return {
        "tic_id": int(tic_id), "ra": ra, "dec": dec, "fov_arcmin": FOV_ARCMIN, "image_px": IMAGE_PX,
        "scale_arcsec_per_px": SCALE_ARCSEC_PER_PX, "tess_pixel_arcsec": TESS_PIXEL_ARCSEC,
        "latest": latest_survey(tic_id), "surveys": surveys, "gaia": neighbours,
        "notes": ["Gaia positions are epoch J2016.0; survey images are older, so high-proper-motion stars appear displaced.",
                  "The marked TESS pixel is 21 arcsec; the real photometric aperture differs per target and sector.",
                  "Images via CDS hips2fits: DESI Legacy Surveys, SkyMapper, DECaPS, Pan-STARRS1 and DSS2 (credits in the README). "
                  "Gaia DR3: ESA/Gaia/DPAC."],
    }


def coverage_report(rows) -> Dict[str, Any]:
    """rows: iterable of (toi_id, tic_id, dec). Which targets have an image, which survey is the latest for each,
    which have none, and which are still being searched. Pure over the cache directory."""
    by_latest: Dict[str, int] = {}
    missing, unfinished, no_neighbours = [], [], []
    total = 0
    for toi_id, tic_id, dec in rows:
        total += 1
        latest = latest_survey(tic_id) if tic_id is not None else None
        if latest is None:
            missing.append(toi_id)
        else:
            by_latest[latest] = by_latest.get(latest, 0) + 1
        if tic_id is not None and latest is not None and not is_complete(tic_id, dec):
            unfinished.append(toi_id)
        if tic_id is None or not os.path.exists(meta_path(tic_id)):
            no_neighbours.append(toi_id)
    return {"n_candidates": total, "with_image": total - len(missing), "latest_survey_counts": by_latest,
            "missing_image": sorted(missing), "newest_search_unfinished": sorted(unfinished),
            "missing_gaia_neighbours": sorted(no_neighbours),
            "all_have_an_image": total > 0 and not missing}
