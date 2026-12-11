"""Offline checks for exact Gaia IDs, cone payloads and checkpoint coverage."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "ml"))

import fetch_neighbours_labelled as fetch  # noqa: E402


def gaia_source(source_id="5616646762986692608", **updates):
    return {
        "source_id": source_id, "ra": "12.001", "dec": "0",
        "phot_g_mean_mag": "9.831047", "parallax": "1.23431", "pmra": "", "pmdec": "",
        **updates,
    }


def csv_star(**updates):
    return {
        "source_id": "5.616646762986693e+18", "ra": "12.0", "dec": "0",
        "Gmag": "9.831047", "Plx": "1.2343", **updates,
    }


def test_verified_identity_preserves_integer_digits():
    candidate = gaia_source()
    distractor = gaia_source("5616646762986692736", phot_g_mean_mag="9.9", ra="12.0")
    assert fetch.validate_identity([csv_star()], [distractor, candidate]) == {
        "source_id": candidate["source_id"], "status": "verified",
    }


def test_unconfirmed_and_ambiguous_identities_remain_unknown():
    candidate = gaia_source()
    other = gaia_source("5616646762986692736", ra="12.00001")
    assert fetch.validate_identity([csv_star()], [candidate, other]) == {
        "source_id": None, "status": "ambiguous",
    }
    assert fetch.validate_identity([csv_star()], [gaia_source(parallax="1.23")]) == {
        "source_id": None, "status": "no_confirmed_candidate",
    }
    assert fetch.validate_identity([csv_star(source_id="")], [candidate]) == {
        "source_id": None, "status": "no_csv_evidence",
    }


def test_payload_marks_only_verified_id_even_when_another_source_is_closer():
    target = gaia_source()
    closer_source = gaia_source("100", ra="12")
    payload = fetch.build_payload(42, (12, 0), [target, closer_source], target["source_id"])
    assert payload["target_source_id"] == target["source_id"]
    assert [source["is_target"] for source in payload["sources"]] == [False, True]
    assert payload["sources"][1]["sep_arcsec"] == 3.6

    absent = fetch.build_payload(42, (12, 0), [closer_source], target["source_id"])
    assert absent["verified_gaia_source_id"] == target["source_id"]
    assert absent["target_source_id"] is None
    assert not any(source["is_target"] for source in absent["sources"])


@pytest.mark.parametrize("updates", [{"ra": "12.06"}, {"phot_g_mean_mag": "19"}])
def test_payload_rejects_out_of_cone_or_out_of_magnitude_results(updates):
    with pytest.raises(ValueError, match="outside"):
        fetch.build_payload(42, (12, 0), [gaia_source(**updates)], None)


def test_separation_wraps_ra():
    assert fetch.separation(359.999, 0, 0.001, 0) == pytest.approx(7.2)


def test_batch_splits_tics_and_preserves_empty_fields(monkeypatch):
    def fake_tap(query, fields):
        assert "UNION ALL" in query
        assert "SELECT 42 AS tid" in query and "SELECT 43 AS tid" in query
        return [gaia_source(tid="42")]

    monkeypatch.setattr(fetch, "tap_csv", fake_tap)
    targets = {t: [csv_star()] for t in (42, 43)}
    ids = {str(t): {"source_id": gaia_source()["source_id"]} for t in targets}
    first, second = fetch.neighbour_batch(list(targets), targets, ids)
    assert first["n_sources"] == 1 and first["target_source_id"] is not None
    assert second["n_sources"] == 0 and second["target_source_id"] is None


def test_coverage_combines_live_and_downloaded_files(tmp_path, monkeypatch):
    live, downloaded = tmp_path / "sky", tmp_path / "neighbours"
    monkeypatch.setattr(fetch, "LIVE_CACHE", live)
    monkeypatch.setattr(fetch, "NEIGHBOURS", downloaded)
    (live / "42").mkdir(parents=True)
    downloaded.mkdir()
    source = gaia_source()
    live_payload = fetch.build_payload(42, (12, 0), [source], source["source_id"])
    fetch.atomic_json(live / "42" / "neighbours.json", live_payload)
    fetch.atomic_json(downloaded / "43.json", fetch.build_payload(43, (12, 0), [], None))
    (downloaded / "44.json").write_text("partial", encoding="utf-8")
    identities = {
        "dataset_sha256": "test",
        "targets": {"42": {"source_id": source["source_id"], "status": "verified"}},
    }
    report = fetch.coverage({42: [], 43: [], 44: []}, identities)
    assert report["n_with_neighbours"] == 2
    assert report["n_with_target_match"] == 1
    assert report["missing_tic_ids"] == [44]
    assert report["counts"]["live_agree_with_verified_id"] == 1
    assert report["downloaded_without_target_match"] == [43]
