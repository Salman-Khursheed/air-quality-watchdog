from aqwatch.config import load_settings


def test_settings_load_and_hold_what_the_code_needs():
    s = load_settings()
    assert len(s["data"]["cities"]) == 22
    assert s["method"]["windows"] == [24, 72, 168]
    assert set(s["splits"]["unseen_cities"]) <= set(s["data"]["cities"])


def test_splits_do_not_overlap():
    p = load_settings()["splits"]
    assert p["build"][1] <= p["validation"][0] < p["validation"][1] <= p["test"][0]
