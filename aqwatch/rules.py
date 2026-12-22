"""Simple checks that need no learning: silent, stuck, impossible and spiking stations.

Each check returns one row per event: station_id, start, end, code, evidence.
"""

import numpy as np
import pandas as pd

from aqwatch.config import load_settings

COLUMNS = ["station_id", "start", "end", "code", "evidence"]


def runs(flag: pd.DataFrame, min_hours: int, max_hours: int | None = None):
    """Yield (station, first row, last row) for every unbroken run of True of the right length."""
    values = flag.to_numpy(dtype=bool)
    edge = np.zeros((1, values.shape[1]), dtype=np.int8)
    steps = np.diff(np.vstack([edge, values.astype(np.int8), edge]), axis=0)
    for j, station in enumerate(flag.columns):
        starts = np.flatnonzero(steps[:, j] == 1)
        ends = np.flatnonzero(steps[:, j] == -1) - 1
        length = ends - starts + 1
        keep = length >= min_hours
        if max_hours is not None:
            keep &= length <= max_hours
        for a, b in zip(starts[keep], ends[keep], strict=True):
            yield station, a, b


def _table(rows: list, code: str) -> pd.DataFrame:
    out = pd.DataFrame(rows, columns=["station_id", "start", "end", "evidence"])
    return out.assign(code=code)[COLUMNS]


def check_offline(wide: pd.DataFrame) -> pd.DataFrame:
    """No valid reading for 12 hours or more, after the station's first reading."""
    limit = load_settings()["rules"]["offline_hours"]
    silent = wide.isna() & wide.notna().cummax()
    rows = [
        (s, wide.index[a], wide.index[b], f"no valid reading for {b - a + 1} hours")
        for s, a, b in runs(silent, limit)
    ]
    return _table(rows, "OFFLINE")


def check_stuck(wide: pd.DataFrame) -> pd.DataFrame:
    """Exactly the same value for 6 or more hours in a row. A missing hour breaks the run."""
    limit = load_settings()["rules"]["stuck_hours"]
    same = wide.eq(wide.shift()) & wide.notna()
    rows = [  # a run of n equal steps covers n + 1 hours
        (
            s,
            wide.index[a - 1],
            wide.index[b],
            f"the same value, {wide[s].iloc[b]:g}, for {b - a + 2} hours",
        )
        for s, a, b in runs(same, limit - 1)
    ]
    return _table(rows, "STUCK")


def check_impossible(pm25: pd.DataFrame, pm10: pd.DataFrame, bad: pd.DataFrame) -> pd.DataFrame:
    """Out of range, or PM2.5 clearly above PM10, for 3 or more hours in a row.

    PM2.5 is part of PM10, so it can never be larger. `bad` marks readings that were out of range.
    """
    r = load_settings()["rules"]
    rows = [
        (s, bad.index[a], bad.index[b], f"readings out of range for {b - a + 1} hours")
        for s, a, b in runs(bad, r["impossible_hours"])
    ]
    both = pm25.columns.intersection(pm10.columns)
    if len(both):
        above = pm25[both] > r["pm_ratio"] * pm10[both]
        rows += [
            (s, above.index[a], above.index[b], f"PM2.5 above PM10 for {b - a + 1} hours")
            for s, a, b in runs(above, r["impossible_hours"])
        ]
    return _table(rows, "IMPOSSIBLE")


def check_spike(wide: pd.DataFrame, expected: pd.DataFrame) -> pd.DataFrame:
    """One or two hours far from both what the neighbours suggest and the station's own last day."""
    r = load_settings()["rules"]
    own = wide.rolling(24, min_periods=12).median().shift(1)
    far = pd.DataFrame(True, index=wide.index, columns=wide.columns)
    for usual in (own, expected[wide.columns]):
        ratio = (wide + 1) / (usual + 1)
        far &= (ratio >= r["spike_ratio"]) | (ratio <= 1 / r["spike_ratio"])
        far &= (wide - usual).abs() >= r["spike_min_difference"]
    rows = []
    for s, a, b in runs(far, 1, r["spike_max_hours"]):
        reading, usual = wide[s].iloc[a : b + 1].mean(), expected[s].iloc[a : b + 1].mean()
        text = f"read {reading:.0f} when about {usual:.0f} was expected"
        rows.append((s, wide.index[a], wide.index[b], text))
    return _table(rows, "SPIKE")
