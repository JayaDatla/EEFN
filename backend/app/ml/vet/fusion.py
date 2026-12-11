"""Train and score a regularized stack over named, out-of-fold branch scores."""

import numpy as np
from sklearn.linear_model import LogisticRegression

BRANCH_SETS = {
    "independent": ("A", "B"), "full": ("A", "B", "C"),
    "drop_a": ("B", "C"), "drop_b": ("A", "C"), "drop_c": ("A", "B"),
}


def branch_probabilities(models, features, rows):
    return {name: model.predict_proba(features[name][rows])[:, 1]
            for name, model in models.items()}


def fit_meta(probabilities, labels, branches):
    return LogisticRegression(C=1.0, max_iter=1000).fit(
        np.column_stack([probabilities[name] for name in branches]), labels
    )


def predict_meta(meta, probabilities, branches):
    return meta.predict_proba(np.column_stack([probabilities[name] for name in branches]))[:, 1]


def predict_fusion(artifact, features):
    """Score aligned arrays whose columns follow the artifact's feature schema."""
    rows = np.arange(len(features[artifact["branches"][0]]))
    probabilities = branch_probabilities(artifact["branch_models"], features, rows)
    return predict_meta(artifact["meta"], probabilities, artifact["branches"])
