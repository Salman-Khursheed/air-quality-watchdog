"""Add a fault to a real station and see whether, and how soon, the detector notices."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from aqwatch.detect import CHECK, FAULTY, OFFLINE, OK, WINDOW, detect
from aqwatch.faults import inject
from aqwatch.gaps import compute_gaps, window_features
from aqwatch.stations import equal_weights

WORST = [OK, CHECK, OFFLINE, FAULTY]


@dataclass(frozen=True)
class Trial:
    before: pd.Series  # the real readings
    after: pd.Series  # with the fault added
    expected: pd.Series
    start: pd.Timestamp  # when the fault begins
    status: str
    code: str
    hours: int | None  # from the start of the fault until it was noticed
    alert: dict | None
    score: float  # how unusual the last three days look
    score_before: float  # the same without the fault
    already: bool  # the station had an open alert before anything was added


def _open(table: pd.DataFrame, pollutant: str, since: pd.Timestamp) -> pd.DataFrame:
    return table[(table["pollutant"] == pollutant) & (table["end"] >= since)]


def _noticed(found, pollutant: str, code: str, start: pd.Timestamp, settings: dict) -> int:
    """Hours from the start of the fault until the alert opened."""
    hour = pd.Timedelta(hours=1)
    if code in ("LOW", "HIGH"):
        t = found.tracks
        t = t[(t["pollutant"] == pollutant) & (t["code"] == code) & (t["end"] >= start)]
        return max(1, int((t["opened"].min() - start) / hour) + 1)
    rows = _open(found.table, pollutant, start)
    began = rows[rows["code"] == code]["start"].max()
    wait = {"STUCK": "stuck_hours", "OFFLINE": "offline_hours", "IMPOSSIBLE": "impossible_hours"}
    need = settings["rules"][wait[code]] if code in wait else 1
    return max(1, int((began - start) / hour) + need)


def _score(wide: pd.DataFrame, weights: pd.DataFrame, station: str) -> float:
    z = window_features(compute_gaps(wide, weights, [station])["gap"], WINDOW).z
    return float(z[station].iloc[-1]) if station in z and len(z) else np.nan


def try_fault(
    readings: dict, station: str, pollutant: str, kind: str, size: float, hours: int, settings: dict
) -> Trial:
    """Damage the last `hours` hours of one station, then run the ordinary detector on it."""
    wide = readings[pollutant]
    weights = equal_weights(wide.columns.union(readings["pm25"].columns)
                            .union(readings["pm10"].columns))  # fmt: skip
    start = wide.index[-hours]
    damaged = wide.copy()
    damaged[station] = inject(wide[station], kind, size, start, hours, seed=1)[0]
    old = detect(readings, weights, settings, only=[station])
    new = detect(readings | {pollutant: damaged}, weights, settings, only=[station])

    now = new.table[(new.table["pollutant"] == pollutant) & new.table["open"]]
    now = now[now["end"] >= start]
    status, code, alert, waited = OK, "", None, None
    if len(now):
        rank = now["status"].map(WORST.index)
        best = now.assign(rank=rank).sort_values(["rank", "severity"]).iloc[-1]
        status, code, alert = best["status"], best["code"], best.to_dict()
        waited = _noticed(new, pollutant, code, start, settings)
    was = old.table[(old.table["pollutant"] == pollutant) & old.table["open"]]
    expected = new.expected[pollutant][station]
    return Trial(wide[station], damaged[station], expected, start, status, code, waited, alert,
                 _score(damaged, weights, station), _score(wide, weights, station),
                 bool(len(was)))  # fmt: skip
