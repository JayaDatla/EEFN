"""Branch B features from cached Gaia DR3 neighbours.

The cache uses Gaia positions at epoch J2016.0. The radii represent circular
search regions at the TESS pixel scale, while real TESS apertures are not circles.
The existing cache query can truncate crowded fields at 400 sources, so counts
and nearest separations describe the available sources.
"""

import json
import math
from pathlib import Path

RADII_ARCSEC = (21, 42, 63)
GAIA_G_LIMIT = 19
BRIGHT_NEIGHBOUR_DELTA_G = 2.5


def load_neighbours(path: str | Path) -> dict:
    """Read one local neighbour file. A missing file raises FileNotFoundError."""
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def contamination_features(payload: dict) -> dict[str, int | float]:
    """Compute inclusive-radius counts, magnitude differences and flux ratios.

    The flux ratio is summed Gaia G-band neighbour flux divided by target flux,
    with no PSF weighting. Separations are in arcseconds from the cached search
    position. Nearest separations use the full cached field at G < 19.
    """
    sources = payload["sources"]
    target_id = payload["target_source_id"]
    # The cache's target ID identifies the same row marked is_target.
    target = None
    if target_id is not None:
        target = next(
            (source for source in sources if str(source["source_id"]) == str(target_id)),
            None,
        )
    target_g = target.get("g") if target is not None else None
    has_target_g = target_g is not None and math.isfinite(target_g)

    neighbours = []
    for source in sources:
        if source is target:
            continue
        g, sep = source.get("g"), source.get("sep_arcsec")
        if g is None or not math.isfinite(g) or g >= GAIA_G_LIMIT:
            continue
        if sep is None or not math.isfinite(sep) or sep < 0:
            continue
        neighbours.append((sep, g - target_g if has_target_g else math.nan))

    features = {
        "target_G": target_g if has_target_g else math.nan,
        "has_target_match": int(target is not None),
        "nearest_sep": min((sep for sep, _ in neighbours), default=math.nan),
        "nearest_bright_sep": min(
            (sep for sep, delta_g in neighbours if delta_g <= BRIGHT_NEIGHBOUR_DELTA_G),
            default=math.nan,
        ),
    }
    for radius in RADII_ARCSEC:
        deltas = [delta_g for sep, delta_g in neighbours if sep <= radius]
        features[f"n_neigh_{radius}"] = len(deltas)
        features[f"contam_ratio_{radius}"] = (
            math.fsum(10 ** (-0.4 * delta_g) for delta_g in deltas)
            if has_target_g else math.nan
        )
        features[f"min_dG_{radius}"] = (
            min(deltas, default=math.nan) if has_target_g else math.nan
        )
    return features
