"""Offline checks for TESS sector selection, real FITS schema and temporal guards."""

import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from astropy.io import fits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "ml"))

from eval_lc_on_tess import observed_transits, temporal_training_mask
from fetch_tess_lc import BTJD_REF, predicted_transits, read_fits, select_product, single_sector_products


def test_sector_priority_is_transit_count_then_span_then_earliest():
    products = [
        {"sector": 3, "start_btjd": 0.5, "end_btjd": 8.5},
        {"sector": 2, "start_btjd": 0.5, "end_btjd": 8.5},
        {"sector": 1, "start_btjd": 0.5, "end_btjd": 7.5},
        {"sector": 4, "start_btjd": 1.99, "end_btjd": 10.01},
    ]
    assert predicted_transits(1.99, 10.01, 2.0, 2.0, 2.0) == 3
    assert predicted_transits(0, 5, 2.0, None, 2.0) == 1
    assert predicted_transits(3, 5, 2.0, None, 2.0) == 0
    product, count = select_product(products, epoch=2.0, period=2.0, duration=2.0)
    assert product["sector"] == 2 and count == 4


def test_mast_dv_and_fast_entries_do_not_count_as_two_minute_products():
    base = {"target_name": "10", "sequence_number": 1, "t_min": 58000, "t_max": 58025}
    observations = [
        {**base, "t_exptime": 120, "obs_id": "tess2018000000000-s0001-s0004-0000000000000010"},
        {**base, "t_exptime": 20, "obs_id": "tess2018000000000-s0001-0000000000000010-0001-a_fast"},
        {**base, "t_exptime": 120, "obs_id": "tess2018000000000-s0001-0000000000000010-0001-a"},
    ]
    assert list(single_sector_products(observations)[10]) == [1]
    assert single_sector_products(observations)[10][1]["filename"].endswith("-a_lc.fits")


def test_fits_checks_ids_flux_and_native_cadence():
    primary = fits.PrimaryHDU()
    primary.header["TICID"], primary.header["SECTOR"] = 10, 1
    time = np.arange(102) / 720
    flux = np.full(len(time), 20.0)
    quality = np.zeros(len(time), dtype=int)
    flux[3], quality[3] = 999.0, 2
    curve = fits.BinTableHDU.from_columns([
        fits.Column(name="TIME", format="D", array=time),
        fits.Column(name="PDCSAP_FLUX", format="D", array=flux),
        fits.Column(name="QUALITY", format="J", array=quality),
    ], name="LIGHTCURVE")
    curve.header["BJDREFI"], curve.header["BJDREFF"] = 2457000, 0.0
    curve.header["TIMEDEL"] = 1 / 720
    buf = io.BytesIO()
    fits.HDUList([primary, curve]).writeto(buf)
    t, f = read_fits(buf.getvalue(), {"tic": 10, "sector": 1})
    np.testing.assert_allclose(t, np.delete(time, 3))
    np.testing.assert_allclose(f, 1.0)
    with pytest.raises(ValueError, match="sector differs"):
        read_fits(buf.getvalue(), {"tic": 10, "sector": 2})


def test_only_observed_events_and_public_historical_sectors_are_counted():
    time = np.array([9.99, 10.0, 10.01, 11.0, 14.0, 21.0])
    assert observed_transits(time, period=4.0, epoch=10.0, duration=2.0) == 2
    cutoff = pd.Timestamp("2020-12-31").to_julian_date() - BTJD_REF
    records = [
        {"product": {"end_btjd": cutoff - 3, "public_release_btjd": cutoff - 1}},
        {"product": {"end_btjd": cutoff - 3, "public_release_btjd": cutoff + 1}},
        {"product": {"end_btjd": cutoff - 3, "public_release_btjd": None}},
        {},
    ]
    assert temporal_training_mask("time_forward_train_to_2020-12-31", records).tolist() == [
        True, False, False, False,
    ]
