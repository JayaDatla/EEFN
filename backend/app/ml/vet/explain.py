"""Branch TreeSHAP with additive attributions to the raw fusion probability.

TreeSHAP is exact in each tree model's margin space. Rescaling through
each probability link preserves additivity, but yields an attribution
of the stack rather than exact Shapley values of the composite model.
Contributions describe model associations. The catalog branch can reflect
the evidence people used to assign the training dispositions.
"""

import numpy as np
from scipy.special import expit
from sklearn.pipeline import Pipeline


def probability_scale(baseline_logit, delta_logit):
    """Slope of the probability link across a margin change."""
    baseline = expit(baseline_logit)
    return np.divide(
        expit(baseline_logit + delta_logit) - baseline, delta_logit,
        out=np.array(baseline * (1 - baseline), copy=True),
        where=np.abs(delta_logit) > 1e-12,
    )


def branch_attributions(model, features, names):
    if isinstance(model, Pipeline):
        transform = model[:-1]
        transformed_names = transform.get_feature_names_out(names).tolist()
        features = transform.transform(features)
        model = model[-1]
    else:
        transformed_names = names
    raw = model.booster_.predict(features, pred_contrib=True)
    base_prob = expit(raw[:, -1])
    shap = raw[:, :-1]
    scaled = shap * probability_scale(raw[:, -1], shap.sum(axis=1))[:, None]
    contributions = np.zeros((len(features), len(names)))
    contributions[:, [names.index(name) for name in transformed_names]] = scaled
    return base_prob, contributions


def attribution_matrix(artifact, features):
    """Return baseline, prediction, and signed columns keyed by (branch, feature)."""
    meta = artifact["meta"]
    keys, blocks = [], []
    baseline_logit = float(meta.intercept_[0])
    for i, branch in enumerate(artifact["branches"]):
        names = list(artifact["feature_columns"][branch])
        baseline, phi = branch_attributions(
            artifact["branch_models"][branch], np.asarray(features[branch]), names
        )
        weight = meta.coef_[0, i]
        baseline_logit = baseline_logit + weight * baseline
        keys.extend((branch, name) for name in names)
        blocks.append(weight * phi)
    logit_contributions = np.column_stack(blocks)
    delta = logit_contributions.sum(axis=1)
    contributions = logit_contributions * probability_scale(baseline_logit, delta)[:, None]
    return expit(baseline_logit), expit(baseline_logit + delta), keys, contributions


def explain_fusion(artifact, features, top_k=5):
    """Explain aligned input rows in probability units. Absent branches have zero share."""
    base, score, keys, matrix = attribution_matrix(artifact, features)
    result = []
    for baseline, probability, row in zip(base, score, matrix, strict=True):
        mass = np.abs(row).sum()
        branches = {}
        for branch in ("A", "B", "C"):
            selected = row[[name == branch for name, _ in keys]]
            branches[branch] = {
                "signed_contribution": float(selected.sum()),
                "absolute_share": float(np.abs(selected).sum() / mass) if mass else 0.0,
            }
        ranked = np.argsort(-np.abs(row), kind="stable")[:top_k]
        result.append({
            "baseline_probability": float(baseline),
            "probability": float(probability),
            "branches": branches,
            "top_features": [{"branch": keys[i][0], "feature": keys[i][1],
                              "contribution": float(row[i])} for i in ranked],
        })
    return result
