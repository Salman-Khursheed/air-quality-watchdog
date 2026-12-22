import json

import numpy as np
import pandas as pd
import pytest
import requests
from synthetic import make_city, multiply_last

from aqwatch import store
from aqwatch.config import SAMPLE


def tidy(wide):
    """The stored form of a made-up city, for both pollutants."""
    long = wide.stack().rename("pm25").reset_index()
    long["station_id"] = long["station_id"].astype(str)
    return long.assign(pm10=long["pm25"] * 1.8, pm25_bad=False, pm10_bad=False)[
        store.COLUMNS["history"]
    ]


def names(ids, city="Testville"):
    return pd.DataFrame({"station_id": list(ids), "city": city, "state": "S",
                         "station_name": [f"Place {i}" for i in ids]})  # fmt: skip


@pytest.fixture(scope="module")
def built():
    wide = multiply_last(make_city(days=100), 0.3, 6, "A")
    return store.build_app_data(tidy(wide), names("ABCDEF"), None, None, "tag", workers=1)


def test_build_makes_every_table(built):
    for name in store.TABLES:
        assert set(store.COLUMNS[name]) <= set(built[name].columns)
    s = built["stations"].set_index("station_id")
    assert s.loc["A", "status_pm25"] == "PROBABLY FAULTY" and s.loc["A", "code_pm25"] == "LOW"
    assert built["status"]["counts"]["pm25"]["OK"] == 5 and built["status"]["reporting"] == 6
    assert built["recent"].ts.nunique() == 90 * 24
    a = built["recent"].query("station_id == 'A'").tail(48)
    assert (a.pm25 / a.expected_pm25).median() == pytest.approx(0.3, abs=0.08)


def test_a_station_that_never_reports_is_offline():
    h = tidy(make_city(days=60))
    h.loc[h.station_id == "B", ["pm25", "pm10"]] = np.nan
    s = store.build_app_data(h, names("ABCDEF"), None, None, workers=1)["stations"]
    assert s.set_index("station_id").loc["B", ["status_pm25", "status_pm10"]].tolist() == [
        "OFFLINE", "OFFLINE",
    ]  # fmt: skip


def test_saved_files_read_back_the_same(built, tmp_path):
    store.save(built, tmp_path)
    back = store.load_folder(tmp_path)
    for name in store.TABLES:
        pd.testing.assert_frame_equal(built[name], back[name], check_dtype=False)
    assert back["status"] == built["status"]
    store.validate(tmp_path, None)


@pytest.mark.parametrize("what", ["older", "fewer", "future", "twice", "empty", "column"])
def test_unfit_files_are_refused(built, tmp_path, what):
    old, new = tmp_path / "old", tmp_path / "new"
    store.save(built, old)
    bad = built | {"status": dict(built["status"])}
    if what == "older":
        bad["status"]["data_up_to"] = "2026-01-02T00:00:00+05:30"
    elif what == "future":
        bad["status"]["data_up_to"] = "2100-01-02T00:00:00+05:30"
    elif what == "fewer":
        bad["status"]["reporting"] = 4  # of 6
    elif what == "twice":
        bad["history"] = pd.concat([built["history"], built["history"].head(1)])
    elif what == "empty":
        bad["recent"] = built["recent"].head(0)
    else:
        bad["recent"] = built["recent"].drop(columns="pm10")
    store.save(bad, new)
    with pytest.raises(store.BadData):
        store.validate(new, old)


def test_published_files_load_from_a_folder(built, tmp_path, monkeypatch):
    store.save(built, tmp_path)
    monkeypatch.setenv("AQWATCH_DATA", str(tmp_path))
    d = store.load_published()
    assert d.problem == "" and len(d.stations) == 6 and len(store.load_history(False))


def test_missing_release_raises_and_the_sample_still_works(monkeypatch):
    def refuse(*_, **__):
        raise requests.ConnectionError("no network")

    monkeypatch.delenv("AQWATCH_DATA", raising=False)
    monkeypatch.setattr(store.requests, "get", refuse)
    with pytest.raises(requests.ConnectionError):
        store.load_published()
    d = store.load_sample("no network")
    assert d.problem == "no network" and len(d.recent) and len(d.stations) >= 15
    assert len(store.load_history(True))


def test_bundled_sample_is_small_and_complete():
    assert sum(f.stat().st_size for f in SAMPLE.iterdir()) < 3e6
    assert json.loads((SAMPLE / "status.json").read_text(encoding="utf-8"))["data_up_to"]
