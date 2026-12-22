import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from synthetic import make_city, multiply_last

from aqwatch.gaps import compute_features, compute_gaps, weighted_median_of_others
from aqwatch.stations import equal_weights


def gaps_of(wide):
    return compute_gaps(wide, equal_weights(wide.columns))


def z_after(wide, window=72):
    f = compute_features(gaps_of(wide), windows=(window,))
    return f[f.ts == wide.index[-1]].set_index("station_id")["z"]


def test_expected_is_the_median_of_the_other_stations():
    y = np.array([[1.0, 2.0, 3.0, 10.0]])
    out = weighted_median_of_others(y, np.ones((4, 4)) - np.eye(4), 3)
    assert out[0].tolist() == [3, 3, 2, 2]


def test_even_number_of_neighbours_averages_the_middle_two():
    y = np.array([[0.0, 1.0, 2.0, 4.0, 9.0]])
    out = weighted_median_of_others(y, np.ones((5, 5)) - np.eye(5), 3)
    assert out[0, 0] == 3.0


def test_a_heavy_neighbour_pulls_the_median():
    w = np.ones((4, 4)) - np.eye(4)
    w[0] = [0, 5, 1, 1]
    assert weighted_median_of_others(np.array([[1.0, 2.0, 3.0, 10.0]]), w, 3)[0, 0] == 2.0


def test_fewer_than_three_neighbours_gives_no_estimate():
    y = np.array([[1.0, 2.0, 3.0, np.nan]])
    out = weighted_median_of_others(y, np.ones((4, 4)) - np.eye(4), 3)
    assert np.isnan(out[0, :3]).all() and out[0, 3] == 2.0


def test_no_peeking():
    wide = make_city(days=70)
    t = wide.index[60 * 24]
    full, cut = compute_features(gaps_of(wide)), compute_features(gaps_of(wide.loc[:t]))
    a, b = (f[f.ts == t].reset_index(drop=True) for f in (full, cut))
    assert a.z.notna().all()
    assert_frame_equal(a, b)


def test_city_wide_event_is_not_flagged():
    assert z_after(multiply_last(make_city(), 4.0, days=2)).abs().max() < 3


def test_half_reading_is_strongly_negative():
    z = z_after(multiply_last(make_city(), 0.5, days=3, station="A"))
    assert z["A"] < -3
    assert z.drop("A").abs().max() < 3


def test_expected_reading_includes_the_normal_gap():
    wide = make_city()
    f = compute_features(gaps_of(multiply_last(wide, 0.5, 3, "A")), windows=(72,))
    expected = f[f.station_id == "A"].set_index("ts")["expected"]
    ratio = (expected / wide["A"]).iloc[-72:].median()  # against the true, unhalved readings
    assert ratio == pytest.approx(1, abs=0.1)


def test_new_station_has_no_score_until_history_exists():
    wide = make_city(days=60)
    wide.loc[wide.index[: 30 * 24], "A"] = np.nan
    f = compute_features(gaps_of(wide), windows=(72,)).set_index(["station_id", "ts"])
    assert f.loc["A", "z"].isna().all()  # 30 days of data is less than baseline plus scale need
    assert pd.notna(f.loc[("B", wide.index[-1]), "z"])


def test_window_needs_80_percent_of_its_hours():
    wide = make_city()
    wide.iloc[-20:, 0] = np.nan
    assert pd.isna(z_after(wide)["A"])
    wide = make_city()
    wide.iloc[-14:, 0] = np.nan
    assert pd.notna(z_after(wide)["A"])
