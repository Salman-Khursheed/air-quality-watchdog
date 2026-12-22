"""The measured results, as words and small tables. Shared by the reports and the web app."""

import json

import numpy as np

from aqwatch.config import REPORTS

NAMES = {"pm25": "PM2.5", "pm10": "PM10"}
METHODS = {
    "own_usual": "1. Own usual level for the hour and month",
    "fixed_gap": "2. Fixed gap from the city median",
    "adaptive": "3. Adaptive gap",
    "scaled": "4. Adaptive gap, scaled (used)",
    "scaled_distance": "5. The same with distance weights",
    "boosted": "6. Gradient-boosted classifier",
}
FAULTS = {
    "low_0.2_72h": "20% too low, 3 days",
    "low_0.3_72h": "30% too low, 3 days",
    "low_0.5_72h": "50% too low, 3 days",
    "high_0.3_72h": "30% too high, 3 days",
    "high_0.5_72h": "50% too high, 3 days",
    "high_1_72h": "100% too high, 3 days",
    "drift_0.5_336h": "Slow drift to 50% too low, 14 days",
    "stuck_0_6h": "Stuck on one value, 6 hours",
    "stuck_0_24h": "Stuck on one value, 24 hours",
    "stuck_0_72h": "Stuck on one value, 3 days",
    "spike_5_1h": "Spike to 5 times, 1 hour",
    "spike_5_2h": "Spike to 5 times, 2 hours",
    "silent_0_12h": "Silent, 12 hours",
    "silent_0_48h": "Silent, 48 hours",
}


def load(name: str) -> dict:
    return json.loads((REPORTS / f"{name}.json").read_text(encoding="utf-8"))


def pct(x: dict | float, digits: int = 0) -> str:
    """A share as a percentage, with its 95% range when it has one."""
    if not isinstance(x, dict):
        return f"{100 * x:.{digits}f}%"
    a, b, c = (f"{100 * x[k]:.{digits}f}" for k in ("value", "low", "high"))
    return f"{a}% ({b} to {c})"


def auc(x: dict) -> str:
    return f"{x['value']:.2f} ({x['low']:.2f} to {x['high']:.2f})"


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in lines)


def mean_auc(group: dict, method: str) -> float:
    return float(np.mean([f[method]["auc"]["value"] for f in group["gap_faults"].values()]))


def caught_at_5(group: dict, fault: str) -> dict:
    if fault in group["gap_faults"]:
        return group["gap_faults"][fault]["scaled"]["caught_5%"]
    return group["rule_faults"][fault]["caught"]


def summary_table(metrics: dict) -> str:
    """The short table for the README."""
    a, b = (metrics["pm25"][g] for g in ("seen_cities", "unseen_cities"))
    keys = ("low_0.2_72h", "low_0.3_72h", "low_0.5_72h", "high_0.5_72h", "drift_0.5_336h",
            "stuck_0_6h", "spike_5_1h", "silent_0_12h")  # fmt: skip
    rows = [[FAULTS[f], pct(caught_at_5(a, f)), pct(caught_at_5(b, f))] for f in keys]
    return table(["Artificial fault added to 2026 PM2.5 data", "Caught", "Caught, unseen cities"],
                 rows)  # fmt: skip
