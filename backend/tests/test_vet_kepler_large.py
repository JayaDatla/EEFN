"""Offline checks for the Ticket 05 archive adapter and usable-KOI gate."""

import io
import sys
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "ml"))

import fetch_kepler_large as fetch  # noqa: E402


@pytest.fixture()
def fits_quarter():
    primary = fits.PrimaryHDU()
    primary.header["KEPLERID"] = 100
    curve = fits.BinTableHDU.from_columns(
        [
            fits.Column(name="TIME", format="D", array=[1.0, 2.0, 3.0, np.nan]),
            fits.Column(name="PDCSAP_FLUX", format="D", array=[20.0, 999.0, 40.0, 30.0]),
            fits.Column(name="SAP_QUALITY", format="J", array=[0, 2, 64, 0]),
        ],
        name="LIGHTCURVE",
    )
    curve.header["BJDREFI"] = 2454834
    curve.header["BJDREFF"] = 0.25
    buffer = io.BytesIO()
    fits.HDUList([primary, curve]).writeto(buffer)
    return buffer.getvalue()


def test_fits_quality_mask_time_reference_and_quarter_normalization(fits_quarter):
    time, flux = fetch.read_quarter(fits_quarter, 100)
    np.testing.assert_array_equal(time, [2.25, 4.25])
    np.testing.assert_allclose(flux, [2 / 3, 4 / 3])


def test_fits_rejects_a_mismatched_kic(fits_quarter):
    with pytest.raises(ValueError, match="requested KIC"):
        fetch.read_quarter(fits_quarter, 101)


def test_cached_star_skips_archive_and_missing_core_is_unusable(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    curves = tmp_path / "curves"
    curves.mkdir()
    fetch.atomic_npz(curves / "100.npz", time=np.arange(100), flux=np.ones(100),
                     products=np.array(["quarter_llc.fits"]), archive_bytes=123)
    monkeypatch.setattr(fetch, "list_products", lambda kic: pytest.fail("Looked up a cached star"))
    assert fetch.download_star(100) == "cached"

    def fake_builder(t, f, period, epoch, duration, stellar):
        features = np.zeros(len(fetch.FEATURE_NAMES))
        features[fetch.DEPTH_INDEX] = np.nan if period == 2 else 0.0
        return features, np.zeros(3), np.zeros(2)

    monkeypatch.setattr(fetch, "build_feature_vector", fake_builder)
    base = {"koi_time0bk": 0, "koi_duration": 1.5, "koi_steff": None,
            "koi_srad": None, "koi_depth": 300}
    rows = [
        {**base, "kepoi_name": "K00001.01", "koi_period": 2},
        {**base, "kepoi_name": "K00001.02", "koi_period": 3},
    ]
    usable, rejected, sizes = fetch.validate_star(100, rows)
    assert [item[0]["kepoi_name"] for item in usable] == ["K00001.02"]
    assert rejected == {"K00001.01": "no_measurable_transit_core_depth"}
    assert sizes == (1, 123)


@pytest.mark.parametrize(
    ("hours", "expected"),
    [(1.99, "under_2h"), (2, "2_to_4h"), (4, "2_to_4h"), (4.01, "over_4h")],
)
def test_duration_bin_edges(hours, expected):
    assert fetch.duration_bin(hours) == expected
