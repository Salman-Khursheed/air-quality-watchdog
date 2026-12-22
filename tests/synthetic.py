"""A made-up city whose stations share one pollution pattern, with known offsets and noise."""

import numpy as np
import pandas as pd

ZONE = "Asia/Kolkata"


def make_city(days=60, stations="ABCDEF", noise=0.12, seed=1, start="2026-01-01"):
    rng = np.random.default_rng(seed)
    t = np.arange(days * 24)
    slow = np.interp(t, np.arange(0, len(t) + 48, 24), rng.normal(0, 0.3, days + 2))
    shared = 4.2 + 0.3 * np.cos(2 * np.pi * (t % 24 - 6) / 24) + slow
    offset = np.linspace(-0.3, 0.3, len(stations))
    logs = shared[:, None] + offset + rng.normal(0, noise, (len(t), len(stations)))
    index = pd.date_range(start, periods=len(t), freq="h", tz=ZONE, name="ts")
    columns = pd.Index(list(stations), name="station_id")
    return pd.DataFrame(np.expm1(logs), index=index, columns=columns)


def multiply_last(wide, factor, days, station=None):
    """Multiply the last few days, for one station or for the whole city."""
    out = wide.copy()
    columns = [station] if station else list(out.columns)
    out.loc[out.index[-days * 24 :], columns] *= factor
    return out
