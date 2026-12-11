"""Offline checks of score additivity and feature ordering for both fusion models."""

import lightgbm as lgb
import numpy as np
import pytest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline

from app.ml.vet.explain import attribution_matrix, explain_fusion, probability_scale
from app.ml.vet.fusion import BRANCH_SETS, branch_probabilities, fit_meta, predict_fusion


@pytest.mark.parametrize("variant", ["independent", "full"])
def test_explanation_reconstructs_score_and_preserves_missing_feature_names(variant):
    x = np.linspace(-1, 1, 40)
    y = (x > 0).astype(int)
    features = {"A": np.column_stack([x, x ** 2]),
                "B": np.column_stack([np.full(len(x), np.nan), -x]),
                "C": np.column_stack([x, x ** 3])}
    names = {"A": ["signal", "square"], "B": ["empty", "inverted"], "C": ["signal", "cube"]}
    branches = BRANCH_SETS[variant]
    models = {}
    for branch in branches:
        model = lgb.LGBMClassifier(n_estimators=8, min_child_samples=2, verbosity=-1, n_jobs=1)
        if branch != "A":
            model = make_pipeline(SimpleImputer(strategy="median"), model)
        with np.errstate(invalid="ignore"):
            models[branch] = model.fit(features[branch], y)
    scores = branch_probabilities(models, features, np.arange(len(y)))
    meta = fit_meta(scores, y, branches)
    artifact = {"branches": branches, "branch_models": models, "meta": meta, "feature_columns": names}
    base, probabilities, keys, phi = attribution_matrix(artifact, features)
    np.testing.assert_allclose(probabilities, predict_fusion(artifact, features), atol=1e-12)
    np.testing.assert_allclose(base + phi.sum(axis=1), probabilities, atol=1e-12)
    assert (phi[:, keys.index(("B", "empty"))] == 0).all()
    assert keys.count(("A", "signal")) == 1
    for row in explain_fusion(artifact, features):
        assert sum(branch["absolute_share"] for branch in row["branches"].values()) == pytest.approx(1)
        if variant == "independent":
            assert row["branches"]["C"] == {"signed_contribution": 0.0, "absolute_share": 0.0}
        strengths = [abs(item["contribution"]) for item in row["top_features"]]
        assert strengths == sorted(strengths, reverse=True)


def test_link_scale_uses_derivative_for_zero_margin_change():
    np.testing.assert_allclose(probability_scale(np.zeros(2), np.array([0.0, 1e-14])), 0.25)
