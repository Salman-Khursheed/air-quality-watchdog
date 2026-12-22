import numpy as np
import pandas as pd
import pytest

from aqwatch.faults import FAULTS, inject


@pytest.fixture
def series():
    index = pd.date_range("2026-01-01", periods=600, freq="h", tz="Asia/Kolkata")
    return pd.Series(50 + 20 * np.sin(np.arange(600) / 4), index=index)


def put(series, kind, size, hours, seed=7, at=200):
    return inject(series, kind, size, series.index[at], hours, seed)


def test_sizes_match_the_plan():
    assert {(f.kind, f.size, f.hours) for f in FAULTS} == {
        ("low", 0.2, 72), ("low", 0.3, 72), ("low", 0.5, 72),
        ("high", 0.3, 72), ("high", 0.5, 72), ("high", 1.0, 72),
        ("drift", 0.5, 336),
        ("stuck", 0, 6), ("stuck", 0, 24), ("stuck", 0, 72),
        ("spike", 5, 1), ("spike", 5, 2),
        ("silent", 0, 12), ("silent", 0, 48),
    }  # fmt: skip


def test_low_and_high_change_real_concentrations(series):
    low, label = put(series, "low", 0.3, 72)
    assert np.allclose(low[label], series[label] * 0.7)
    assert np.allclose(low[~label], series[~label])
    assert label.sum() == 72
    high, label = put(series, "high", 1.0, 72)
    assert np.allclose(high[label], series[label] * 2)


def test_drift_ends_at_half(series):
    out, label = put(series, "drift", 0.5, 336)
    ratio = (out / series)[label]
    assert ratio.iloc[-1] == pytest.approx(0.5)
    assert ratio.is_monotonic_decreasing and ratio.iloc[0] > 0.99


def test_stuck_holds_one_value_and_fills_gaps(series):
    series.iloc[203] = np.nan
    out, label = put(series, "stuck", 0, 6)
    assert out[label].nunique() == 1 and out[label].notna().all()


def test_silent_and_spike(series):
    out, label = put(series, "silent", 0, 12)
    assert out[label].isna().all() and label.sum() == 12
    out, label = put(series, "spike", 5, 2)
    assert np.allclose(out[label], series[label] * 5)


def test_same_seed_same_result(series):
    a, b, c = (inject(series, "low", 0.3, None, 72, seed)[0] for seed in (1, 1, 2))
    pd.testing.assert_series_equal(a, b)
    assert not a.equals(c)


def test_unknown_kind_is_refused(series):
    with pytest.raises(ValueError, match="kind"):
        put(series, "odd", 1, 5)
