"""Offline acceptance tests for the frozen Ticket 01 benchmark."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "ml"))

from benchmark import (  # noqa: E402
    DATA_PATH,
    FOLD_SEEDS,
    GROUPED,
    TIME_CUTOFFS,
    Benchmark,
    time_protocol,
)

pytestmark = pytest.mark.skipif(not Path(DATA_PATH).is_file(), reason="Labelled TOI CSV is absent")


@pytest.fixture(scope="module")
def benchmark():
    return Benchmark()


def test_label_mapping(benchmark):
    assert benchmark.data.groupby("tfopwg_disp")["label"].unique().map(list).to_dict() == {
        "CP": [1], "KP": [1], "FP": [0], "FA": [0],
    }
    assert benchmark.data["label"].value_counts().to_dict() == {1: 1323, 0: 1344}


def test_grouped_folds_hold_out_stars(benchmark):
    repeats = benchmark.protocols[GROUPED]
    assert [repeat["seed"] for repeat in repeats] == list(FOLD_SEEDS)
    stars = benchmark.data["tid"].to_numpy()
    for repeat in repeats:
        assert len(repeat["folds"]) == 5
        per_repeat_test = []
        for fold in repeat["folds"]:
            train, test = fold["train"], fold["test"]
            assert not np.intersect1d(stars[train], stars[test]).size
            assert sorted(train + test) == list(benchmark.data.index)
            per_repeat_test.extend(test)
        assert sorted(per_repeat_test) == list(benchmark.data.index)


@pytest.mark.parametrize("cutoff", TIME_CUTOFFS)
def test_time_forward_excludes_all_training_stars(benchmark, cutoff):
    data = benchmark.data
    dates = pd.to_datetime(data["toi_created"], errors="coerce")
    split = benchmark.protocols[time_protocol(cutoff)][0]["folds"][0]
    train, test = split["train"], split["test"]
    expected_train = data.index[dates <= cutoff].tolist()
    expected_test = data.index[(dates > cutoff) & ~data["tid"].isin(data.loc[train, "tid"])].tolist()
    assert train == expected_train
    assert test == expected_test
    assert train and test


@pytest.mark.parametrize("column", ["label", "tfopwg_disp", "rowupdate", "release_date", "toi_created"])
def test_evaluate_rejects_forbidden_columns_before_fitting(benchmark, column):
    with pytest.raises(ValueError, match=f"Forbidden benchmark features: {column}"):
        benchmark.evaluate(None, [column], GROUPED)


def test_shuffled_labels_score_near_chance(benchmark):
    assert 0.45 <= benchmark.shuffled_check()["roc_auc"] <= 0.55
