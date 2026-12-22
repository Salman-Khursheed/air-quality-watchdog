import numpy as np
import pandas as pd
import pytest
from synthetic import make_city, multiply_last
from test_store import names, tidy

from aqwatch import refresh, store

CITY = "Jodhpur"  # any city from the settings


def recent_file(wide, path, **changes):
    """The upstream 15-minute file, with its original columns and wrong time label."""
    h = tidy(wide)
    h["ts"] = h["ts"].dt.tz_localize(None).dt.tz_localize("UTC")
    quarters = pd.concat([h.assign(ts=h["ts"] + pd.Timedelta(minutes=m)) for m in (0, 15, 30, 45)])
    raw = pd.DataFrame({
        "Station ID": quarters.station_id, "City": CITY, "State": "S",
        "Station Name": "Place", "Timestamp": quarters.ts,
        "PM2.5 (µg/m³)": quarters.pm25, "PM10 (µg/m³)": quarters.pm10,
        "WS (m/s)": 1.0, "WD (deg)": 1.0, "RH (%)": 1.0,
    }).rename(columns=changes)  # fmt: skip
    raw.to_parquet(path, index=False)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """A stored version up to day 94 and a recent file with days 93 to 100."""
    wide = multiply_last(make_city(days=100), 0.3, 9, "A")
    stored = store.build_app_data(
        tidy(wide.iloc[: 94 * 24]), names("ABCDEF", CITY), None, None, "old", workers=1
    )
    path = tmp_path_factory.mktemp("raw") / "recent.parquet"
    recent_file(wide.iloc[93 * 24 :], path)
    return wide, stored, path


def same(a, b):
    for name in store.TABLES:
        pd.testing.assert_frame_equal(a[name], b[name], check_dtype=False)


def test_running_twice_gives_the_same_result(world):
    wide, stored, path = world
    recent = refresh.read_recent(path)
    once = refresh.update(stored, recent, "new", workers=1)
    twice = refresh.update(once, recent, "new", workers=1)
    same(once, twice)
    assert once["history"].ts.max() == wide.index[-1]
    a = once["alerts"].query("station_id == 'A' and pollutant == 'pm25' and code == 'LOW'")
    assert len(a) == 1 and a.open.all()  # one alert that carried on, not two


def test_refreshing_matches_building_everything_at_once(world):
    wide, stored, path = world
    once = refresh.update(stored, refresh.read_recent(path), "new", workers=1)
    whole = store.build_app_data(tidy(wide), names("ABCDEF", CITY), None, None, workers=1)
    left, right = (d["alerts"].drop(columns=["expected", "actual"]) for d in (once, whole))
    pd.testing.assert_frame_equal(left, right, check_dtype=False, rtol=1e-3)


def test_hours_between_stored_and_new_come_from_the_full_history(world):
    wide, stored, path = world
    asked = []

    def fill(first, last):
        asked.append((first, last))
        return tidy(wide.loc[first:last]).assign(city=CITY, state="S", station_name="Place")

    short = stored | {"history": stored["history"].query("ts < @wide.index[90 * 24]")}
    out = refresh.update(short, refresh.read_recent(path), "new", fill=fill, workers=1)
    assert asked == [(wide.index[90 * 24], wide.index[93 * 24 - 1])]
    assert out["history"].ts.nunique() == len(wide)


def test_a_missing_reading_never_wipes_a_stored_one():
    stored = tidy(make_city(days=2))
    new = stored.assign(pm25=np.nan, pm10=np.nan)
    pd.testing.assert_frame_equal(refresh.merge_hours(stored, new, 210)[["pm25"]],
                                  stored.sort_values(["station_id", "ts"])[["pm25"]]
                                  .reset_index(drop=True))  # fmt: skip
    better = stored.assign(pm25=stored.pm25 + 1)
    assert (refresh.merge_hours(stored, better, 210).pm25.sum()) > stored.pm25.sum()
    assert refresh.merge_hours(stored, new, 1).ts.nunique() == 24


@pytest.fixture
def live(world, tmp_path, monkeypatch):
    """A folder of current files, with the network replaced by the recent file above."""
    wide, stored, path = world
    current = tmp_path / "app"
    store.save(stored, current)
    monkeypatch.setattr(refresh, "CURRENT", current)
    monkeypatch.setattr(refresh, "NEW", tmp_path / "app_new")
    monkeypatch.setattr(refresh, "LIVE", tmp_path / "live")
    monkeypatch.setattr(refresh, "RECENT_FILE", path)
    monkeypatch.setattr(refresh, "remote_etag", lambda url: "new")
    monkeypatch.setattr(refresh, "download_file", lambda *a: None)
    real = store.build_app_data
    monkeypatch.setattr(store, "build_app_data", lambda *a, **k: real(*a, **k | {"workers": 1}))
    return current


def untouched(folder):
    return store.load_folder(folder)["status"]["source_etag"] == "old"


def test_refresh_replaces_the_files_and_then_has_nothing_to_do(live, tmp_path):
    assert refresh.refresh() is True
    assert not untouched(live) and (tmp_path / "live" / "status.json").exists()
    assert refresh.refresh() is False


def test_unchanged_source_stops_early(live, monkeypatch):
    monkeypatch.setattr(refresh, "remote_etag", lambda url: "old")
    assert refresh.refresh() is False


def test_changed_columns_fail_clearly_and_keep_the_old_files(live, world, tmp_path, monkeypatch):
    path = tmp_path / "changed.parquet"
    recent_file(world[0].tail(48), path, **{"PM10 (µg/m³)": "PM 10"})
    monkeypatch.setattr(refresh, "RECENT_FILE", path)
    with pytest.raises(ValueError, match="lost these columns: PM10"):
        refresh.refresh()
    assert untouched(live)


def test_moved_file_keeps_the_old_files(live, monkeypatch):
    def gone(url):
        raise OSError("404 Not Found")

    monkeypatch.setattr(refresh, "remote_etag", gone)
    with pytest.raises(OSError, match="404"):
        refresh.refresh()
    assert untouched(live)


def test_a_bad_file_never_replaces_a_good_one(live, world, tmp_path, monkeypatch):
    path = tmp_path / "few.parquet"
    wide = world[0].copy()
    wide.iloc[80 * 24 :, 2:] = np.nan  # four of six stations fall silent
    recent_file(wide.iloc[93 * 24 :], path)
    monkeypatch.setattr(refresh, "RECENT_FILE", path)
    with pytest.raises(store.BadData, match="Only 2 stations report"):
        refresh.refresh()
    assert untouched(live) and not (tmp_path / "live").exists()


def test_a_late_file_adds_nothing_and_loses_nothing(live, world, tmp_path, monkeypatch):
    path = tmp_path / "late.parquet"
    recent_file(world[0].iloc[85 * 24 : 92 * 24], path)
    monkeypatch.setattr(refresh, "RECENT_FILE", path)
    before = store.load_folder(live)
    assert refresh.refresh() is True
    after = store.load_folder(live)
    assert after["status"]["data_up_to"] == before["status"]["data_up_to"]
    pd.testing.assert_frame_equal(after["history"], before["history"])
