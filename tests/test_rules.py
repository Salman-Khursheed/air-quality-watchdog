import numpy as np
import pandas as pd
import pytest
from synthetic import make_city

from aqwatch.gaps import compute_gaps, window_features
from aqwatch.rules import check_impossible, check_offline, check_spike, check_stuck
from aqwatch.stations import equal_weights

COLUMNS = ["station_id", "start", "end", "code", "evidence"]


@pytest.fixture
def wide():
    return make_city(days=50)


def test_stuck_at_the_limit_triggers_and_one_hour_less_does_not(wide):
    wide.iloc[100:106, 0] = 40.0
    wide.iloc[200:205, 1] = 40.0
    out = check_stuck(wide)
    assert list(out.columns) == COLUMNS
    assert out[["station_id", "start", "end", "code"]].values.tolist() == [
        ["A", wide.index[100], wide.index[105], "STUCK"]
    ]


def test_a_missing_hour_breaks_a_stuck_run(wide):
    wide.iloc[100:111, 0] = 40.0
    wide.iloc[105, 0] = np.nan
    assert check_stuck(wide).empty


def test_offline_at_the_limit_triggers_and_one_hour_less_does_not(wide):
    wide.iloc[-12:, 0] = np.nan
    wide.iloc[-11:, 1] = np.nan
    wide.iloc[300:320, 2] = np.nan
    out = check_offline(wide)
    assert sorted(out.station_id) == ["A", "C"]
    assert set(out.code) == {"OFFLINE"}


def test_offline_is_not_reported_before_a_station_first_appears(wide):
    wide.iloc[:200, 0] = np.nan
    assert check_offline(wide).empty


def none_bad(wide):
    return pd.DataFrame(False, index=wide.index, columns=wide.columns)


def test_pm25_above_pm10_needs_three_hours_and_more_than_ten_percent(wide):
    pm10 = wide * 2
    pm10.iloc[100:103, 0] = wide.iloc[100:103, 0] / 1.11
    pm10.iloc[100:102, 1] = wide.iloc[100:102, 1] / 1.11
    pm10.iloc[100:110, 2] = wide.iloc[100:110, 2] / 1.09
    out = check_impossible(wide, pm10, none_bad(wide))
    assert out.station_id.tolist() == ["A"] and out.code.tolist() == ["IMPOSSIBLE"]
    assert "PM10" in out.evidence.iloc[0]


def test_out_of_range_needs_three_hours(wide):
    bad = none_bad(wide)
    bad.iloc[100:103, 0] = True
    bad.iloc[100:102, 1] = True
    out = check_impossible(wide, wide * 2, bad)
    assert out.station_id.tolist() == ["A"]
    assert "range" in out.evidence.iloc[0]


def test_impossible_works_without_the_other_pollutant(wide):
    assert check_impossible(wide, wide.iloc[:, :0], none_bad(wide)).empty


def spikes(wide):
    gaps = compute_gaps(wide, equal_weights(wide.columns))
    expected = np.expm1(gaps["neighbours"] + window_features(gaps["gap"], 72).B)
    return check_spike(wide, expected)


def test_spike_of_one_or_two_hours_triggers_and_three_does_not(wide):
    base = wide.copy()
    base.iloc[-60:] = 60.0 + np.arange(6)
    base.iloc[-20, 0] *= 5
    base.iloc[-20:-18, 1] *= 5
    base.iloc[-20:-17, 2] *= 5
    out = spikes(base)
    assert sorted(out.station_id) == ["A", "B"]
    assert set(out.code) == {"SPIKE"}


def test_city_wide_spike_is_not_a_spike(wide):
    wide.iloc[-20:-18] *= 5
    assert spikes(wide).empty


def test_spike_uses_no_later_data(wide):
    wide.iloc[-20, 0] *= 5
    assert not spikes(wide).empty
    first = spikes(wide.iloc[:-18])
    assert not first.empty
