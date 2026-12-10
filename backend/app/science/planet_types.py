"""
Planet types from conventional definitions: a size class (planet radius) and a thermal class (equilibrium
temperature). This is rule-based grouping, not machine-learning clustering, and it is about what a candidate
WOULD be if it is a planet: it says nothing about whether it is one.

There is no formal definition of these classes (the IAU only defines "planet" versus "dwarf planet"). The edges
below follow Kepler-style size classes that are widely used (about 1.25 / 2 / 6 / 15 / 22 R_Earth); they are a
convention, they are not verified against a primary source here, and all of them live in the two tables below so
they can be changed in one place. Edges are half-open: [low, high).

* Size uses the TOI table's planet radius. If it is missing, the radius recomputed from the Gaia stellar radius
  is used and `radius_source` says so. Above 22 R_Earth the object is "not planet-sized" (consistent with the
  unphysical-radius check), and a radius above ~8 R_Earth also gets the giant-planet/brown-dwarf note elsewhere.
* Thermal class uses the zero-albedo equilibrium temperature (an upper bound, see LIMITATIONS.md). If only the
  insolation is known, T_eq = 278.6 K * S^(1/4) is used (S in Earth units, zero albedo).
* A candidate that lacks the needed input gets None for that part, never a default class.
"""
from typing import Any, Dict, Optional

SIZE_CLASSES = [
    # key, label, low (R_Earth), high (R_Earth)
    ("earth_size", "Earth-size", 0.0, 1.25),
    ("super_earth", "Super-Earth", 1.25, 2.0),
    ("neptune_size", "Neptune-size", 2.0, 6.0),
    ("jupiter_size", "Jupiter-size", 6.0, 15.0),
    ("very_large", "Very large", 15.0, 22.0),
]
NOT_PLANET_SIZED = ("not_planet_sized", "Not planet-sized (> 22 R⊕)")
MAX_PLANET_RADIUS_EARTH = 22.0

THERMAL_CLASSES = [
    # key, label, low (K), high (K), zero-albedo equilibrium temperature
    ("cool", "Cool", 0.0, 500.0),
    ("warm", "Warm", 500.0, 1000.0),
    ("hot", "Hot", 1000.0, 1e9),
]
EARTH_TEQ_K = 278.6   # zero-albedo equilibrium temperature at 1 AU around the Sun


def teq_from_insolation(insol_earth: Optional[float]) -> Optional[float]:
    if insol_earth is None or insol_earth <= 0:
        return None
    return EARTH_TEQ_K * insol_earth ** 0.25


def size_class(radius_earth: Optional[float]) -> Optional[Dict[str, Any]]:
    if radius_earth is None or radius_earth != radius_earth or radius_earth <= 0:
        return None
    if radius_earth >= MAX_PLANET_RADIUS_EARTH:
        return {"key": NOT_PLANET_SIZED[0], "label": NOT_PLANET_SIZED[1]}
    for key, label, lo, hi in SIZE_CLASSES:
        if lo <= radius_earth < hi:
            return {"key": key, "label": label}
    return None


def thermal_class(teq_kelvin: Optional[float]) -> Optional[Dict[str, Any]]:
    if teq_kelvin is None or teq_kelvin != teq_kelvin or teq_kelvin <= 0:
        return None
    for key, label, lo, hi in THERMAL_CLASSES:
        if lo <= teq_kelvin < hi:
            return {"key": key, "label": label}
    return None


def classify(radius_earth: Optional[float], eqt_kelvin: Optional[float] = None, insol_earth: Optional[float] = None,
             radius_source: str = "toi_table") -> Dict[str, Any]:
    """Size and thermal class for one candidate. Any part that cannot be determined is None."""
    teq, teq_source = eqt_kelvin, "toi_table_eqt"
    if teq is None:
        teq, teq_source = teq_from_insolation(insol_earth), "from_insolation"
    s, t = size_class(radius_earth), thermal_class(teq)
    if s and t and s["key"] != NOT_PLANET_SIZED[0]:
        label = f"{t['label']} {s['label']}"
    elif s and s["key"] != NOT_PLANET_SIZED[0]:
        label = f"{s['label']} (temperature unknown)"
    elif s:
        label = s["label"]
    else:
        label = None
    return {
        "size_class": s["key"] if s else None, "size_label": s["label"] if s else None,
        "thermal_class": t["key"] if t else None, "thermal_label": t["label"] if t else None,
        "type_label": label,
        "radius_earth": radius_earth, "radius_source": radius_source if s else None,
        "teq_kelvin": round(teq, 1) if teq else None, "teq_source": teq_source if t else None,
    }


def classify_candidate(cand: Any, host: Any = None) -> Dict[str, Any]:
    """From an ORM candidate (and optionally its host): the TOI radius, else the Gaia-derived one."""
    rade = getattr(cand, "rade", None)
    source = "toi_table"
    if rade is None and host is not None:
        from app.science.flags import flag_values
        rade = flag_values(cand, host).get("derived_planet_radius_earth")
        source = "derived_from_gaia_radius"
    return classify(rade, getattr(cand, "eqt", None), getattr(cand, "insol", None), radius_source=source)


def definitions() -> Dict[str, Any]:
    return {
        "size_classes": [{"key": k, "label": l, "min_radius_earth": lo, "max_radius_earth": hi}
                         for k, l, lo, hi in SIZE_CLASSES],
        "not_planet_sized": {"key": NOT_PLANET_SIZED[0], "min_radius_earth": MAX_PLANET_RADIUS_EARTH},
        "thermal_classes": [{"key": k, "label": l, "min_teq_k": lo, "max_teq_k": hi if hi < 1e8 else None}
                            for k, l, lo, hi in THERMAL_CLASSES],
        "notes": ["Conventional edges, not a formal definition; not verified against a primary source.",
                  "Equilibrium temperature assumes zero albedo, an upper bound.",
                  "A type describes what a candidate would be if it is a planet; it does not say it is one."],
    }
