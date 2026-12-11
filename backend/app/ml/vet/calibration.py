"""Held-out score calibration and symmetric abstention bands."""

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

BANDS = ((0.5, 0.5), (0.4, 0.6), (0.35, 0.65), (0.25, 0.75))


def log_odds(p):
    p = np.clip(np.asarray(p), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


def fit_calibrators(p, y):
    if np.unique(y).size != 2:
        raise ValueError("Calibration requires both labels on held-out rows")
    return {
        "isotonic": IsotonicRegression(out_of_bounds="clip").fit(p, y),
        "sigmoid": LogisticRegression(C=1.0).fit(log_odds(p), y),
    }


def calibrated_probabilities(calibrators, p):
    return {"raw": p, "isotonic": calibrators["isotonic"].predict(p),
            "sigmoid": calibrators["sigmoid"].predict_proba(log_odds(p))[:, 1]}


def reliability(p, y):
    bins = np.minimum((p * 10).astype(int), 9)
    return [
        {"lo": i / 10, "hi": (i + 1) / 10, "n": int(mask.sum()),
         "mean_probability": float(p[mask].mean()) if mask.any() else None,
         "positive_fraction": float(y[mask].mean()) if mask.any() else None}
        for i in range(10) for mask in [bins == i]
    ]


def abstention(p, y):
    result = []
    for low, high in BANDS:
        keep = (p < low) | (p >= high)
        n = int(keep.sum())
        result.append({"band": [low, high], "n_answered": n, "n_abstained": len(p) - n,
                       "coverage": n / len(p), "abstained_fraction": 1 - n / len(p),
                       "accuracy_answered": float(np.mean((p[keep] >= 0.5) == y[keep])) if n else None})
    return result
