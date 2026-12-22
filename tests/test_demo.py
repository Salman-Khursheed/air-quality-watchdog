import pandas as pd
import pytest
from synthetic import make_city

from aqwatch.config import load_settings
from aqwatch.demo import try_fault


@pytest.fixture(scope="module")
def readings():
    wide = make_city(days=120)
    none = pd.DataFrame(False, index=wide.index, columns=wide.columns)
    return {"pm25": wide, "pm10": wide * 1.8, "pm25_bad": none, "pm10_bad": none}


@pytest.mark.parametrize(
    ("kind", "size", "hours", "status", "code", "within"),
    [
        ("low", 0.6, 96, "PROBABLY FAULTY", "LOW", 72),
        ("high", 0.6, 96, "NEEDS CHECKING", "HIGH", 72),
        ("stuck", 0, 48, "PROBABLY FAULTY", "STUCK", 7),
        ("silent", 0, 48, "OFFLINE", "OFFLINE", 12),
        ("low", 0.01, 96, "OK", "", None),
    ],
)
def test_the_detector_answers(readings, kind, size, hours, status, code, within):
    t = try_fault(readings, "A", "pm25", kind, size, hours, load_settings())
    assert (t.status, t.code) == (status, code) and not t.already
    assert (t.hours is None) if within is None else (1 <= t.hours <= within)
    assert t.start == t.after.index[-hours] and (t.alert is None) == (within is None)
