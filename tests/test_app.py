import pandas as pd
import pytest
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

from aqwatch import store
from aqwatch.config import ROOT, SAMPLE

PAGES = ["overview", "station", "city", "try_it", "about"]


@pytest.fixture(autouse=True)
def fresh():
    st.cache_resource.clear()
    st.cache_data.clear()
    yield
    st.cache_resource.clear()


def open_page(name):
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=60).run()
    if name != "overview":
        at.switch_page(f"app_pages/{name}.py").run()
    assert not at.exception, at.exception
    return at


@pytest.fixture
def working(monkeypatch):
    monkeypatch.setenv("AQWATCH_DATA", str(SAMPLE))


@pytest.mark.parametrize("name", PAGES)
def test_page_opens(working, name):
    at = open_page(name)
    assert at.title and not at.warning


@pytest.mark.parametrize("name", PAGES)
def test_page_opens_without_the_release(monkeypatch, name):
    def refuse(*_, **__):
        raise requests.ConnectionError("no network")

    monkeypatch.delenv("AQWATCH_DATA", raising=False)
    monkeypatch.setattr(store.requests, "get", refuse)
    at = open_page(name)
    assert "built-in sample" in at.warning[0].value


@pytest.mark.parametrize("name", PAGES)
def test_page_opens_with_empty_data(working, monkeypatch, name):
    real = store.load_published()
    empty = store.AppData(real.stations.head(0), real.recent.head(0), real.alerts.head(0),
                          real.status | {"warnings": {}})  # fmt: skip
    monkeypatch.setattr(store, "load_published", lambda: empty)
    at = open_page(name)
    assert "no readings to show" in " ".join(i.value for i in at.info)


@pytest.mark.parametrize("name", PAGES)
def test_page_opens_when_no_station_has_readings_or_coordinates(working, monkeypatch, name):
    real = store.load_published()
    stations = real.stations.assign(lat=float("nan"), lon=float("nan"), status_pm25="OFFLINE",
                                    code_pm25="OFFLINE")  # fmt: skip
    recent = real.recent.assign(pm25=float("nan"), expected_pm25=float("nan"))
    blank = store.AppData(stations, recent, real.alerts.head(0), real.status)
    monkeypatch.setattr(store, "load_published", lambda: blank)
    open_page(name)


def test_every_station_opens(working):
    data = store.load_published()
    at = open_page("station")
    for city in sorted(data.stations.city.unique()):
        at.selectbox[0].set_value(city).run()
        for option in data.stations[data.stations.city == city].station_id.head(4):
            at.selectbox[1].set_value(option).run()
            assert not at.exception


def test_two_opposite_alerts_are_explained(working, monkeypatch):
    real = store.load_published()
    one = real.alerts[real.alerts.open & (real.alerts.code == "LOW")].head(1)
    both = pd.concat([one, one.assign(code="HIGH", status="NEEDS CHECKING")])
    data = store.AppData(real.stations, real.recent, both, real.status)
    monkeypatch.setattr(store, "load_published", lambda: data)
    at = open_page("station")
    at.selectbox[0].set_value(one.city.iloc[0]).run()
    at.selectbox[1].set_value(one.station_id.iloc[0]).run()
    at.button_group[0].set_value(one.pollutant.iloc[0]).run()
    assert "changed more than once" in " ".join(m.value for m in at.markdown)


def test_try_it_notices_a_large_fault_and_misses_a_tiny_one(working):
    at = open_page("try_it")
    at.selectbox[0].set_value("Kolkata").run()
    at.selectbox[1].set_value("site_5126").run()
    at.slider[0].set_value(80).run()
    assert not at.exception and at.subheader[0].value.startswith("Noticed after")
    at.slider[0].set_value(5).run()
    assert at.subheader[0].value == "Not noticed"
    for kind in ("high", "drift", "stuck", "silent"):
        at.selectbox[2].set_value(kind).run()
        assert not at.exception


def test_try_it_says_when_a_station_was_already_close_to_the_limit(working):
    at = open_page("try_it")
    at.selectbox[0].set_value("Jaipur").run()
    at.selectbox[1].set_value("site_5725").run()
    at.slider[0].set_value(5).run()
    assert "already close to the limit" in " ".join(c.value for c in at.caption)


def test_pollutant_switch_works_on_every_page(working):
    for name in PAGES[:4]:
        at = open_page(name)
        at.button_group[0].set_value("pm10").run()
        assert not at.exception


def test_wording_never_suggests_live_data_or_tampering(working):
    text = " ".join(p.read_text(encoding="utf-8").lower() for p in (ROOT / "app_pages").iterdir()
                    if p.suffix == ".py")  # fmt: skip
    for word in (" live ", "real time", "real-time", "tamper", "fake"):
        assert word not in text
    about = open_page("about")
    shown = " ".join(m.value for m in [*about.markdown, *about.info])
    assert "not health advice" in shown and "not an official source" in shown
    assert "Made by " in shown and "zenodo.24869180" in shown and "CPCB" in shown
    assert isinstance(pd.Timestamp(store.load_published().status["data_up_to"]), pd.Timestamp)


@pytest.mark.parametrize("days, told", [(3, False), (40, True)])
def test_old_readings_are_pointed_out(working, monkeypatch, days, told):
    real = store.load_published()
    end = pd.Timestamp.now(tz="Asia/Kolkata") - pd.Timedelta(days=days)
    dated = store.AppData(real.stations, real.recent, real.alerts,
                          real.status | {"data_up_to": end.isoformat()})  # fmt: skip
    monkeypatch.setattr(store, "load_published", lambda: dated)
    shown = " ".join(i.value for i in open_page("overview").info)
    assert ("has not published newer readings" in shown) == told
    assert ("40 days old" in shown) == told
