import numpy as np
import pytest
from sklearn.metrics import roc_auc_score
from synthetic import make_city

from aqwatch.evaluate import (
    LENGTH,
    auc_with_range,
    choose_simplest,
    median_ignoring_gaps,
    rule_result,
    share_with_range,
    window_scores,
)
from aqwatch.gaps import compute_gaps, window_features
from aqwatch.stations import equal_weights


def test_auc_matches_sklearn_and_range_contains_it():
    rng = np.random.default_rng(0)
    clean, faulty = rng.normal(0, 1, 900), rng.normal(1, 1, 900)
    station = np.repeat(np.arange(30), 30)
    out = auc_with_range(clean, faulty, station)
    truth = roc_auc_score(np.repeat([0, 1], 900), np.concatenate([clean, faulty]))
    assert out["value"] == pytest.approx(truth, abs=1e-3)
    assert out["low"] < truth < out["high"]


def test_range_is_wider_when_stations_differ():
    rng = np.random.default_rng(0)
    station = np.repeat(np.arange(30), 30)
    same = rng.random(900) < 0.5
    differ = station < 15
    a, b = share_with_range(same, station), share_with_range(differ, station)
    assert b["high"] - b["low"] > 2 * (a["high"] - a["low"])


def test_median_ignoring_gaps_matches_numpy():
    x = np.random.default_rng(1).normal(size=(50, 21))
    x[x > 1] = np.nan
    assert np.allclose(median_ignoring_gaps(x, 1), np.nanmedian(x, axis=1))
    x[0, 3:] = np.nan
    assert np.isnan(median_ignoring_gaps(x, 5)[0])


def test_simplest_method_within_the_margin_is_chosen():
    order = ["a", "b", "c"]
    assert choose_simplest({"a": 0.80, "b": 0.895, "c": 0.90}, order, 0.01) == "b"
    assert choose_simplest({"a": 0.80, "b": 0.885, "c": 0.90}, order, 0.01) == "c"


def test_sample_scores_equal_the_real_feature_code():
    wide = make_city(days=80)
    gap = compute_gaps(wide, equal_weights(wide.columns))["gap"]
    segment = gap.to_numpy().T[:, -LENGTH:]
    for window in (24, 72, 168):
        f = window_features(gap, window)
        H, B = window_scores(segment, window)
        assert np.allclose(H, f.H.iloc[-1]) and np.allclose(B, f.B.iloc[-1])


def test_rule_result_counts_caught_faults():
    rng = np.random.default_rng(2)
    clean = np.exp(rng.normal(4, 0.4, (40, LENGTH)))
    station = np.repeat(np.arange(8), 5)
    expected = np.full_like(clean, 55.0)
    stuck = rule_result("stuck", 0, 24, clean, expected, station)
    assert stuck["caught"]["value"] == 1 and stuck["false_alarms"]["value"] == 0
    silent = rule_result("silent", 0, 12, clean, expected, station)
    assert silent["caught"]["value"] == 1
