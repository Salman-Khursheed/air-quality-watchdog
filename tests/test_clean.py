from pathlib import Path

import pandas as pd
import pytest

from aqwatch.clean import RAW_NAMES, clean, clean_values, load_hourly, sunniest_hour, to_hourly

SAMPLE_FILE = Path(__file__).parent / "data" / "hourly_sample.parquet"


def make_raw(*times, pm25=50.0, pm10=90.0):
    raw = pd.DataFrame({"ts": pd.to_datetime(list(times))})
    raw = raw.assign(
        station_id="site_1", city="Testpur", state="Test", station_name="A, Testpur",
        pm25=pm25, pm10=pm10, ws=1.0, wd=90.0, rh=50.0,
    )
    return raw.rename(columns={v: k for k, v in RAW_NAMES.items()})


def test_timezone_is_relabelled_not_shifted():
    raw = make_raw("2026-01-01 12:00:00+00:00")
    assert str(clean(raw).ts.iloc[0]) == "2026-01-01 12:00:00+05:30"


def test_sun_peaks_at_midday():
    sample = pd.read_parquet(SAMPLE_FILE)
    assert sunniest_hour(sample) in (11, 12, 13)


def test_invalid_values_become_missing():
    assert clean_values([0, -5, 985, 999.99, 60]).isna().tolist() == [True] * 4 + [False]


def test_invalid_values_are_remembered():
    out = clean(make_raw("2026-01-01 12:00:00+00:00", pm25=999.99))
    assert out.pm25.isna().all() and out.pm25_bad.all() and not out.pm10_bad.any()


def test_missing_column_gives_a_clear_message():
    raw = make_raw("2026-01-01 12:00:00+00:00").drop(columns="PM10 (µg/m³)")
    with pytest.raises(ValueError, match="PM10"):
        clean(raw)


def quarter_hours(values):
    times = pd.date_range("2026-01-01 10:00", periods=len(values), freq="15min", tz="UTC")
    return make_raw(*times, pm25=values)


def test_hour_needs_three_of_four_readings():
    nan = float("nan")
    out = to_hourly(clean(quarter_hours([10, 20, 30, nan, 10, 20, nan, nan])))
    assert out.pm25.iloc[0] == pytest.approx(20)
    assert pd.isna(out.pm25.iloc[1])
    assert out.pm10.tolist() == pytest.approx([90, 90])
    assert out.ts.dt.hour.tolist() == [10, 11]


def test_load_hourly_filters_city_and_dates():
    out = load_hourly(SAMPLE_FILE, ["Jodhpur"], "2026-04-02", "2026-04-04", ["pm25", "pm10"])
    assert out.ts.min() == pd.Timestamp("2026-04-02", tz="Asia/Kolkata")
    assert out.ts.max() == pd.Timestamp("2026-04-03 23:00", tz="Asia/Kolkata")
    assert out.station_id.nunique() == 5
    assert load_hourly(SAMPLE_FILE, ["Pune"], "2026-04-02", "2026-04-04", ["pm25"]).empty
