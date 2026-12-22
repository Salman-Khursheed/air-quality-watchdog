"""Add artificial faults to real readings, so that the right answer is known."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Fault:
    kind: str
    size: float
    hours: int
    label: str

    @property
    def key(self) -> str:
        return f"{self.kind}_{self.size:g}_{self.hours}h"


FAULTS = [
    Fault("low", 0.2, 72, "Reads 20% too low for 3 days"),
    Fault("low", 0.3, 72, "Reads 30% too low for 3 days"),
    Fault("low", 0.5, 72, "Reads 50% too low for 3 days"),
    Fault("high", 0.3, 72, "Reads 30% too high for 3 days"),
    Fault("high", 0.5, 72, "Reads 50% too high for 3 days"),
    Fault("high", 1.0, 72, "Reads 100% too high for 3 days"),
    Fault("drift", 0.5, 336, "Drifts down to 50% over 14 days"),
    Fault("stuck", 0, 6, "Stuck for 6 hours"),
    Fault("stuck", 0, 24, "Stuck for 24 hours"),
    Fault("stuck", 0, 72, "Stuck for 72 hours"),
    Fault("spike", 5, 1, "Reads 5 times too high for 1 hour"),
    Fault("spike", 5, 2, "Reads 5 times too high for 2 hours"),
    Fault("silent", 0, 12, "Silent for 12 hours"),
    Fault("silent", 0, 48, "Silent for 48 hours"),
]
GAP_FAULTS = [f for f in FAULTS if f.kind in ("low", "high", "drift")]
RULE_FAULTS = [f for f in FAULTS if f.kind in ("stuck", "spike", "silent")]


def damage(values: np.ndarray, kind: str, size: float, hours: int) -> np.ndarray:
    """Damage the last `hours` of every row of concentrations (µg/m³)."""
    out = values.copy()
    part = out[..., -hours:]
    if kind == "low":
        part *= 1 - size
    elif kind == "high":
        part *= 1 + size
    elif kind == "drift":
        part *= 1 - size * np.arange(1, hours + 1) / hours
    elif kind == "stuck":
        rows = pd.DataFrame(np.atleast_2d(values)).ffill(axis=1).to_numpy()
        part[...] = rows[..., -hours].reshape(*values.shape[:-1], 1)
    elif kind == "spike":
        part *= size
    elif kind == "silent":
        part[...] = np.nan
    else:
        raise ValueError(f"unknown fault kind: {kind}")
    return out


def inject(
    series: pd.Series, kind: str, size: float, start: pd.Timestamp | None, hours: int, seed: int
) -> tuple[pd.Series, pd.Series]:
    """Damage one station's readings for `hours` hours from `start`.

    Without a start, `seed` picks one at random, so the same seed gives the same result.

    Returns the damaged series and a True/False label for each hour.
    """
    if start is None:
        first = int(np.random.default_rng(seed).integers(0, max(1, len(series) - hours + 1)))
    else:
        first = int(series.index.searchsorted(start))
    last = min(len(series), first + hours)
    out = series.astype(float).copy()
    damaged = damage(out.to_numpy()[:last], kind, size, last - first)
    out.iloc[:last] = damaged
    label = pd.Series(False, index=series.index)
    label.iloc[first:last] = True
    return out, label
