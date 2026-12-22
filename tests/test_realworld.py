import numpy as np
import pandas as pd
import pytest

from aqwatch.averages import city_average_effect, flagged_hours
from aqwatch.realworld import embassy_to_local_hour


def test_embassy_half_past_utc_becomes_a_whole_indian_hour():
    out = embassy_to_local_hour(pd.Series(["2026-01-01 00:30:00", "2026-01-01 18:30:00"]))
    assert [str(t) for t in out] == ["2026-01-01 06:00:00+05:30", "2026-01-02 00:00:00+05:30"]


def table():
    index = pd.date_range("2026-01-01", periods=48, freq="h", tz="Asia/Kolkata", name="ts")
    wide = pd.DataFrame({"A": 100.0, "B": 100.0, "C": 40.0}, index=index)
    alerts = pd.DataFrame({
        "station_id": ["C"], "pollutant": ["pm25"], "code": ["LOW"],
        "status": ["PROBABLY FAULTY"], "start": [index[0]], "end": [index[23]],
    })  # fmt: skip
    return wide, alerts


def test_flagged_hours_cover_the_alert_only():
    wide, alerts = table()
    out = flagged_hours(wide, alerts)
    assert out["C"].sum() == 24 and not out[["A", "B"]].any().any()


def test_city_average_without_flagged_stations():
    wide, alerts = table()
    out = city_average_effect(wide, alerts)
    assert out["all"].tolist() == pytest.approx([80, 80])
    assert out["kept"].tolist() == pytest.approx([100, 80])
    assert np.allclose(out["flagged"], [1, 0])
