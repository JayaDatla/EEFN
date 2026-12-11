"""Offline tests for neighbour features using small hand-made Gaia payloads."""

import json
import math
from copy import deepcopy

import pytest

from app.ml.vet.contamination import contamination_features, load_neighbours


def source(source_id, g, sep_arcsec, *, is_target=False):
    return {"source_id": source_id, "g": g, "sep_arcsec": sep_arcsec, "is_target": is_target}


def matched(*neighbours):
    target = source("100", 12.0, 0.2, is_target=True)
    return {"target_source_id": "100", "sources": [target, *neighbours]}


def test_matched_target_with_no_neighbours():
    features = contamination_features(matched())

    assert features["has_target_match"] == 1
    assert features["target_G"] == 12.0
    assert math.isnan(features["nearest_sep"])
    assert math.isnan(features["nearest_bright_sep"])
    for radius in (21, 42, 63):
        assert features[f"n_neigh_{radius}"] == 0
        assert features[f"contam_ratio_{radius}"] == 0.0
        assert math.isnan(features[f"min_dG_{radius}"])


def test_equal_brightness_neighbour_has_unit_flux_ratio():
    features = contamination_features(matched(source("101", 12.0, 9.0)))

    assert features["n_neigh_21"] == 1
    assert features["contam_ratio_21"] == 1.0
    assert features["min_dG_21"] == 0.0
    assert features["nearest_sep"] == features["nearest_bright_sep"] == 9.0


def test_faint_neighbour_contributes_flux_but_is_not_bright():
    features = contamination_features(matched(source("101", 17.0, 9.0)))

    assert features["contam_ratio_21"] == pytest.approx(0.01)
    assert features["min_dG_21"] == 5.0
    assert features["nearest_sep"] == 9.0
    assert math.isnan(features["nearest_bright_sep"])


def test_unmatched_target_keeps_positions_and_marks_magnitude_features_unknown():
    data = {"target_source_id": None, "sources": [source("101", 14.0, 20.0)]}
    features = contamination_features(data)

    assert features["has_target_match"] == 0
    assert features["nearest_sep"] == 20.0
    assert math.isnan(features["target_G"])
    assert math.isnan(features["nearest_bright_sep"])
    for radius in (21, 42, 63):
        assert features[f"n_neigh_{radius}"] == 1
        assert math.isnan(features[f"contam_ratio_{radius}"])
        assert math.isnan(features[f"min_dG_{radius}"])


def test_matched_target_with_missing_magnitude_has_unknown_ratios():
    data = matched(source("101", 13.0, 9.0))
    data["sources"][0]["g"] = None
    features = contamination_features(data)

    assert features["has_target_match"] == 1
    assert features["n_neigh_21"] == 1
    assert math.isnan(features["target_G"])
    assert math.isnan(features["contam_ratio_21"])
    assert math.isnan(features["min_dG_21"])
    assert math.isnan(features["nearest_bright_sep"])


def test_radius_and_bright_boundaries_include_exact_matches():
    features = contamination_features(matched(
        source("101", 17.0, 21.0),
        source("102", 14.5, 42.0),
        source("103", 12.0, 63.0),
        source("104", 11.0, 63.01),
    ))

    assert [features[f"n_neigh_{r}"] for r in (21, 42, 63)] == [1, 2, 3]
    assert [features[f"min_dG_{r}"] for r in (21, 42, 63)] == [5.0, 2.5, 0.0]
    assert features["contam_ratio_63"] == pytest.approx(1.11)
    assert features["nearest_sep"] == 21.0
    assert features["nearest_bright_sep"] == 42.0


def test_magnitude_cutoff_filters_sources_at_or_above_19():
    features = contamination_features(matched(
        source("101", 19.0, 5.0),
        source("102", 20.0, 7.0),
        source("103", 18.999, 70.0),
    ))

    assert features["nearest_sep"] == 70.0
    assert features["n_neigh_63"] == 0
    assert features["contam_ratio_63"] == 0.0


def test_features_are_order_invariant_without_mutating_payload():
    data = matched(
        source("101", 11.0, 12.0),
        source("102", 13.1, 8.0),
        source("103", 17.3, 6.0),
    )
    original = deepcopy(data)
    reordered = {**data, "sources": list(reversed(data["sources"]))}

    assert contamination_features(data) == contamination_features(reordered)
    assert data == original


def test_loader_reads_local_json_and_reports_missing_file(tmp_path):
    path = tmp_path / "neighbours.json"
    with pytest.raises(FileNotFoundError):
        load_neighbours(path)

    data = matched(source("101", 12.0, 9.0))
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_neighbours(path) == data
