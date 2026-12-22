import re

import pytest

from aqwatch.explain import CODES, explain

BANNED = re.compile(
    r"tamper|fake|manipulat|fraud|cheat|falsif|doctored|nan|None|NaT|\blive|real time",
    re.IGNORECASE,
)


def alert(code, **kw):
    base = {
        "code": code, "status": "NEEDS CHECKING", "pollutant": "pm25", "start": "2026-12-03 05:00",
        "end": "2026-12-06 04:00", "open": True, "expected": 92.3, "actual": 45.1,
        "evidence": "72-hour gap against 30 days", "severity": 2.0,
    }  # fmt: skip
    return base | kw


def test_low_reads_exactly_as_planned():
    assert explain(alert("LOW")) == (
        "Read about 45 µg/m³ while its neighbours suggest about 92. "
        "This gap started on 3 Dec and is unusual for this station."
    )


def test_high_always_mentions_real_pollution():
    for kw in ({}, {"expected": None, "actual": float("nan")}, {"open": False}):
        text = explain(alert("HIGH", **kw))
        assert text.endswith("This could also be real pollution nearby.")


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("missing", [None, float("nan")])
def test_every_template_survives_missing_values(code, missing):
    full = explain(alert(code))
    empty = explain(alert(code, expected=missing, actual=missing, start=missing, end=missing,
                          evidence=missing))  # fmt: skip
    for text in (full, empty):
        assert len(text) > 20 and text.endswith(".") and not BANNED.search(text)


def test_closed_alert_says_when_it_ended():
    assert "ended on 6 Dec" in explain(alert("LOW", open=False))


def test_other_year_is_written_out():
    assert "3 Dec 2025" in explain(alert("LOW", start="2025-12-03 05:00"))


def test_all_codes_are_covered():
    assert set(CODES) == {"OFFLINE", "STUCK", "IMPOSSIBLE", "SPIKE", "LOW", "HIGH"}
    with pytest.raises(KeyError):
        explain(alert("OTHER"))
