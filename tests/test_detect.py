import copy

import numpy as np
import pandas as pd
import pytest
from synthetic import make_city, multiply_last

from aqwatch.config import load_settings
from aqwatch.detect import accept_new_normal, current_status, detect
from aqwatch.stations import equal_weights

LIMITS = {"low_check": 3.0, "low_faulty": 5.0, "high_check": 3.0, "high_strong": 5.0,
          "long_low": 4.0, "long_high": 4.0}  # fmt: skip


@pytest.fixture
def settings():
    s = copy.deepcopy(load_settings())
    s["thresholds"] = {"pm25": LIMITS, "pm10": LIMITS}
    s["accepted_changes"] = []
    return s


def readings(wide):
    none = pd.DataFrame(False, index=wide.index, columns=wide.columns)
    return {"pm25": wide, "pm10": wide * 1.8, "pm25_bad": none, "pm10_bad": none}


def run(wide, settings, **kw):
    return detect(readings(wide), equal_weights(wide.columns), settings, **kw)


def pm25(alerts, *codes):
    t = alerts.table
    return t[(t.pollutant == "pm25") & t.code.isin(codes)]


def status(wide, settings, alerts=None):
    r = readings(wide)
    alerts = alerts or run(wide, settings)
    s, warnings = current_status(r, equal_weights(wide.columns), alerts, settings)
    return s[s.pollutant == "pm25"].set_index("station_id")["status"], warnings


def test_clean_city_has_no_alerts(settings):
    wide = make_city(days=90)
    assert run(wide, settings).table.empty
    assert (status(wide, settings)[0] == "OK").all()


def test_low_station_is_found_with_one_open_episode(settings):
    wide = multiply_last(make_city(days=90), 0.4, 5, "A")
    out = pm25(run(wide, settings), "LOW", "HIGH")
    assert len(out) == 1
    a = out.iloc[0]
    assert (a.station_id, a.code, a.status, a.open) == ("A", "LOW", "PROBABLY FAULTY", True)
    assert a.actual / a.expected == pytest.approx(0.4, abs=0.1)
    began = wide.index[-5 * 24]
    assert abs(a.start - began) <= pd.Timedelta(hours=12)
    assert status(wide, settings)[0]["A"] == "PROBABLY FAULTY"


def test_high_never_goes_above_needs_checking(settings):
    wide = multiply_last(make_city(days=90), 6.0, 5, "A")
    out = pm25(run(wide, settings), "HIGH")
    assert out.status.tolist() == ["NEEDS CHECKING"]


def test_fault_of_60_days_is_still_open_on_day_60(settings):
    wide = multiply_last(make_city(days=150), 0.5, 60, "A")
    out = pm25(run(wide, settings), "LOW")
    assert out.station_id.tolist() == ["A"] and out.open.all()


def test_alert_closes_after_24_normal_hours_and_leaves_no_echo(settings):
    wide = make_city(days=120)
    wide.iloc[60 * 24 : 75 * 24, 0] *= 0.4
    out = pm25(run(wide, settings), "LOW", "HIGH")
    assert out.code.tolist() == ["LOW"] and not out.open.any()
    ended = wide.index[75 * 24]
    assert abs(out.end.iloc[0] - ended) <= pd.Timedelta(hours=60)


def test_slow_permanent_drift_is_caught_by_the_180_day_comparison(settings):
    wide = make_city(days=330)
    n = 100 * 24
    wide.iloc[-n:, 0] *= np.linspace(1, 0.55, n)
    out = pm25(run(wide, settings), "LOW")
    assert out.station_id.tolist() == ["A"] and out.open.all()


def test_accepted_change_stops_being_flagged(settings):
    wide = multiply_last(make_city(days=200), 0.5, 60, "A")
    day = wide.index[-60 * 24]
    changed = accept_new_normal(settings, "A", f"{day:%Y-%m-%d}")
    assert settings["accepted_changes"] == []
    alerts = run(wide, changed)
    assert not pm25(alerts, "LOW", "HIGH").open.any()
    assert status(wide, changed, alerts)[0]["A"] == "OK"


def test_events_of_one_type_less_than_12_hours_apart_are_joined(settings):
    wide = make_city(days=60)
    wide.iloc[1000:1010, 0] = 50.0
    wide.iloc[1015:1025, 0] = 60.0
    wide.iloc[1000:1010, 1] = 50.0
    wide.iloc[1030:1040, 1] = 60.0
    out = pm25(run(wide, settings), "STUCK")
    assert out.station_id.value_counts().to_dict() == {"A": 1, "B": 2}


def test_most_of_a_city_failing_gives_not_enough_data_and_a_warning(settings):
    wide = make_city(days=90)
    for s, factor in zip("ABCD", (0.15, 0.2, 6, 8), strict=True):
        wide = multiply_last(wide, factor, 5, s)
    state, warnings = status(wide, settings)
    assert warnings["pm25"]
    assert not set(state) & {"PROBABLY FAULTY", "NEEDS CHECKING"}


def test_offline_and_too_few_neighbours(settings):
    wide = make_city(days=60, stations="ABCDE")
    wide.iloc[-20:, 0] = np.nan
    assert status(wide, settings)[0]["A"] == "OFFLINE"
    wide.iloc[-200:, 1] = np.nan
    assert status(wide, settings)[0]["C"] == "NOT ENOUGH DATA"


def test_new_station_has_not_enough_data_but_rules_still_run(settings):
    wide = make_city(days=60)
    wide.iloc[: 50 * 24, 0] = np.nan
    assert status(wide, settings)[0]["A"] == "NOT ENOUGH DATA"
    wide.iloc[-8:, 0] = 55.0
    assert status(wide, settings)[0]["A"] == "PROBABLY FAULTY"


def test_resuming_matches_running_everything_at_once(settings):
    wide = make_city(days=200)
    wide.iloc[80 * 24 : 90 * 24, 1] *= 0.4
    wide = multiply_last(wide, 0.4, 20, "A")
    whole = run(wide, settings)
    cut = wide.index[-7 * 24]
    first = run(wide.loc[: cut - pd.Timedelta(hours=1)], settings)
    second = run(wide, settings, prior=first.tracks, cutoff=cut)
    pd.testing.assert_frame_equal(whole.table, second.table)
    third = run(wide, settings, prior=second.tracks, cutoff=cut)
    pd.testing.assert_frame_equal(second.table, third.table)
    pd.testing.assert_frame_equal(second.tracks, third.tracks)


def test_out_of_range_is_believed_when_the_whole_city_is_extreme(settings):
    wide = make_city(days=60)
    for level, expected in ((8, 0), (1, 1)):  # a smoke episode, then an ordinary night
        r = readings(wide.copy())
        r["pm25"].iloc[-20:-10] = 90.0 * level + np.arange(6)
        r["pm10"] = r["pm25"] * 1.8
        r["pm25"].iloc[-20:-10, 0] = np.nan
        r["pm25_bad"].iloc[-20:-10, 0] = True
        out = pm25(detect(r, equal_weights(wide.columns), settings), "IMPOSSIBLE")
        assert len(out) == expected


def test_weak_change_becomes_normal_again_but_a_strong_one_does_not(settings):
    settings["thresholds"]["pm25"] = LIMITS | {"long_low": 99, "long_high": 99}
    wide = make_city(days=150, noise=0.2)
    weak = multiply_last(wide, 0.84, 60, "A")
    strong = multiply_last(wide, 0.5, 60, "A")
    a, b = (pm25(run(w, settings), "LOW").query("station_id == 'A'") for w in (weak, strong))
    assert len(a) and not a.open.any() and set(a.status) == {"NEEDS CHECKING"}
    assert b.open.tolist() == [True] and b.status.tolist() == ["PROBABLY FAULTY"]


def test_open_alert_shows_its_present_level_and_closed_one_its_worst(settings):
    settings["thresholds"]["pm25"] = LIMITS | {"long_low": 99, "long_high": 99}
    wide = make_city(days=110)
    wide.iloc[-20 * 24 : -10 * 24, 0] *= 0.4
    wide.iloc[-10 * 24 :, 0] *= 0.79  # still low, but no longer by much
    now = pm25(run(wide, settings), "LOW")
    assert now.open.tolist() == [True] and now.status.tolist() == ["NEEDS CHECKING"]
    wide.iloc[-10 * 24 :, 0] /= 0.79
    after = pm25(run(wide, settings), "LOW")
    assert after.open.tolist() == [False] and after.status.tolist() == ["PROBABLY FAULTY"]


def test_closed_alert_reports_its_worst_readings_not_its_last(settings):
    wide = make_city(days=120)
    wide.iloc[60 * 24 : 75 * 24, 0] *= 0.4
    a = pm25(run(wide, settings), "LOW").iloc[0]
    assert not a.open and a.actual / a.expected == pytest.approx(0.4, abs=0.08)


def test_asking_for_one_station_gives_the_same_answer_as_asking_for_all(settings):
    wide = multiply_last(make_city(days=90), 0.4, 5, "B")
    wide.iloc[500:510, 1] = 50.0
    every, one = run(wide, settings), run(wide, settings, only=["B"])
    mine = every.table[every.table.station_id == "B"].reset_index(drop=True)
    pd.testing.assert_frame_equal(mine, one.table)
    pd.testing.assert_series_equal(every.expected["pm25"]["B"], one.expected["pm25"]["B"])


def test_expected_readings_do_not_follow_a_fault(settings):
    wide = make_city(days=150)
    truth = wide["A"].copy()
    wide = multiply_last(wide, 0.4, 60, "A")
    expected = run(wide, settings).expected["pm25"]["A"]
    assert (expected / truth).iloc[-20 * 24 :].median() == pytest.approx(1, abs=0.08)
