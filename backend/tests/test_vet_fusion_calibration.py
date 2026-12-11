"""Offline checks for the fusion inputs and calibration holdout contract."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "ml"))

from calibrate import calibration_split
from train_fusion import verify_disjoint
from app.ml.vet.calibration import abstention, calibrated_probabilities, fit_calibrators, reliability
from app.ml.vet.fusion import fit_meta, predict_meta


def test_meta_uses_the_declared_branch_order():
    a = np.linspace(0.1, 0.9, 20)
    scores = {"A": a, "B": np.full(20, 0.7), "C": 1 - a}
    y = (a > 0.5).astype(int)
    model = fit_meta(scores, y, ("A", "B"))
    output = predict_meta(model, scores, ("A", "B"))
    assert np.all(np.diff(output) > 0)
    np.testing.assert_array_equal(output, predict_meta(model, {**scores, "C": a}, ("A", "B")))


def test_forward_calibration_removes_early_siblings():
    data = SimpleNamespace(
        stars=np.array([1, 2, 3, 4, 5, 1]),
        bench=SimpleNamespace(data=pd.DataFrame({"toi_created": pd.date_range("2020-01-01", periods=6)})),
    )
    fit, cal = calibration_split(data, np.arange(6), 42, "time_forward_train_to_2020-12-31")
    assert fit.tolist() == [1, 2, 3, 4]
    assert cal.tolist() == [5]
    verify_disjoint(data.stars, fit, cal)
    with pytest.raises(ValueError, match="TIC-disjoint"):
        verify_disjoint(data.stars, np.array([0]), cal)


def test_calibration_reliability_and_abstention_boundaries():
    p = np.array([0.0, 0.2, 0.35, 0.4, 0.65, 1.0])
    y = np.array([0, 1, 0, 1, 1, 1])
    calibrated = calibrated_probabilities(fit_calibrators(p, y), p)
    for p_hat in calibrated.values():
        assert np.all(np.diff(p_hat) >= 0)
        assert sum(row["n"] for row in reliability(p_hat, y)) == len(p)
    band = abstention(p, y)[2]
    assert band["n_answered"] == 4
    assert band["n_abstained"] == 2
    assert band["accuracy_answered"] == 0.75
