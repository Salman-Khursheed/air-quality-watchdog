"""The core method: how far is a station from its neighbours, and is that far for this station?

Every value at hour t uses only data up to and including hour t.
"""

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from aqwatch.config import load_settings

TINY = 1e-9


def weighted_median_of_others(
    y: np.ndarray, weights: np.ndarray, min_count: int, targets: list[int] | None = None
) -> np.ndarray:
    """For each hour (row) and station (column), the weighted median of the other stations.

    When the weights split exactly in half, the two middle values are averaged, so equal weights
    give the ordinary median. The result is missing with fewer than `min_count` neighbours.
    `targets` limits the work to some of the columns.
    """
    hours, stations = y.shape
    targets = list(range(stations)) if targets is None else targets
    order = np.argsort(y, axis=1)  # missing values sort last
    ranked = np.take_along_axis(y, order, axis=1)
    seen = ~np.isnan(ranked)
    rows = np.arange(hours)
    out = np.full((hours, len(targets)), np.nan)
    for column, s in enumerate(targets):
        w = weights[s][order] * seen
        counted = (w > 0).sum(axis=1)
        running = np.cumsum(w, axis=1)
        half = running[:, -1:] / 2
        low = (running >= half * (1 - TINY)).argmax(axis=1)
        high = (running > half * (1 + TINY)).argmax(axis=1)
        middle = (ranked[rows, low] + ranked[rows, high]) / 2
        out[:, column] = np.where(counted >= min_count, middle, np.nan)
    return out


def compute_gaps(
    wide: pd.DataFrame, weights: pd.DataFrame, only: list[str] | None = None
) -> pd.DataFrame:
    """Compare every station with its neighbours, on a log scale.

    `wide` has one row per hour and one column per station. The result has two blocks of columns:
    `neighbours` (what the others suggest) and `gap` (the station minus that). `only` names the
    stations to work out; every station still counts as a neighbour.
    """
    y = np.log1p(wide.to_numpy(dtype=float))
    w = weights.loc[wide.columns, wide.columns].to_numpy()
    names = wide.columns if only is None else wide.columns[wide.columns.isin(only)]
    at = wide.columns.get_indexer(names)
    e = weighted_median_of_others(y, w, load_settings()["method"]["min_neighbours"], list(at))
    return pd.concat(
        {
            "neighbours": pd.DataFrame(e, index=wide.index, columns=names),
            "gap": pd.DataFrame(y[:, at] - e, index=wide.index, columns=names),
        },
        axis=1,
    )


@dataclass(frozen=True)
class Features:
    """Hour by station tables for one window length."""

    window: int
    H: pd.DataFrame  # gap now
    B: pd.DataFrame  # normal gap
    dev: pd.DataFrame  # change in the gap
    scale: pd.DataFrame  # how much the gap usually changes at this station
    z: pd.DataFrame


def recent_gap(gap: pd.DataFrame, window: int) -> pd.DataFrame:
    share = load_settings()["method"]["window_min_share"]
    return gap.rolling(window, min_periods=math.ceil(share * window)).median()


def normal_gap(gap: pd.DataFrame, window: int) -> pd.DataFrame:
    """Median gap over the 30 days that end where the window starts."""
    m = load_settings()["method"]
    return gap.rolling(m["baseline_hours"], min_periods=m["baseline_min_hours"]).median().shift(
        window
    )


def usual_change(dev: pd.DataFrame, window: int) -> pd.DataFrame:
    """Typical size of `dev` over the 120 days that end where the window starts."""
    m = load_settings()["method"]
    spread = dev.abs().rolling(m["scale_hours"], min_periods=m["scale_min_hours"]).median()
    return (1.4826 * spread).clip(lower=m["scale_floor"]).shift(window)


def window_features(gap: pd.DataFrame, window: int) -> Features:
    H, B = recent_gap(gap, window), normal_gap(gap, window)
    dev = H - B
    scale = usual_change(dev, window)
    return Features(window, H, B, dev, scale, dev / scale)


def compute_features(gaps: pd.DataFrame, windows=(24, 72, 168)) -> pd.DataFrame:
    """The same features as one long table, with one row per station, hour and window."""
    parts = []
    for window in windows:
        f = window_features(gaps["gap"], window)
        tables = {k: getattr(f, k) for k in ("H", "B", "dev", "scale", "z")}
        tables["expected"] = np.expm1(gaps["neighbours"] + f.B)
        long = pd.concat({k: v.stack(future_stack=True) for k, v in tables.items()}, axis=1)
        long.index.names = ["ts", "station_id"]
        parts.append(long.reset_index().assign(window=window))
    columns = ["station_id", "ts", "window", "H", "B", "dev", "scale", "z", "expected"]
    return pd.concat(parts, ignore_index=True)[columns]
