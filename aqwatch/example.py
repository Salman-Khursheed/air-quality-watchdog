"""The worked example in docs/METHOD.md: one real alert, one hour, every step of the sum."""

import json

import numpy as np
import pandas as pd

from aqwatch.charts import ACCENT, SECOND, plt, save
from aqwatch.config import REPORTS, load_settings
from aqwatch.detect import WINDOW, detect
from aqwatch.explore import load_names
from aqwatch.gaps import compute_gaps, recent_gap
from aqwatch.pipeline import city_readings, load_city
from aqwatch.stations import equal_weights

CITY, STATION, NEAR = "Kolkata", "site_5111", "2026-06-20"
FILE = REPORTS / "worked_example.json"
CHART = REPORTS / "images" / "worked_example.png"


def write_example() -> None:
    """Write reports/worked_example.json and its chart, for the hour in which the alert opened."""
    settings = load_settings()
    names = {s: n.removesuffix(f", {CITY}") for s, n in load_names().items()}
    df = load_city(CITY, "2025-06-01")
    readings = city_readings(df)
    weights = equal_weights(sorted(df["station_id"].unique()))
    found = detect(readings, weights, settings, only=[STATION])
    wide = readings["pm25"]

    t = found.tracks.query("pollutant == 'pm25' and kind == 'short' and code == 'LOW'")
    near = pd.Timestamp(NEAR, tz=wide.index.tz)
    track = t.loc[(t["opened"] - near).abs().idxmin()]
    hour = track["opened"]
    gaps = compute_gaps(wide, weights, [STATION])
    recent = float(recent_gap(gaps["gap"], WINDOW).at[hour, STATION])
    # the detector's own normal gap and spread, which leave out hours it had already found faulty
    normal, spread = track["normal"], track["scale"]
    others = wide.loc[hour].drop(STATION).dropna().sort_values()
    limits = settings["thresholds"]["pm25"]
    alert = found.table.query("pollutant == 'pm25' and code == 'LOW'")
    alert = alert[(alert["start"] <= hour) & (alert["end"] >= hour)].iloc[0]
    out = {
        "station": names[STATION],
        "city": CITY,
        "hour": hour.isoformat(),
        "read": round(float(wide.at[hour, STATION]), 1),
        "neighbours": {names[s]: round(float(v), 1) for s, v in others.items()},
        "neighbour_median": round(float(np.expm1(gaps["neighbours"].at[hour, STATION])), 1),
        "gap_this_hour": round(float(gaps["gap"].at[hour, STATION]), 3),
        "gap_72h": round(recent, 3),
        "normal_gap": round(normal, 3),
        "change": round(recent - normal, 3),
        "usual_change": round(spread, 3),
        "z": round((recent - normal) / spread, 2),
        "needs_checking_beyond": -round(limits["low_check"], 2),
        "probably_faulty_beyond": -round(limits["low_faulty"], 2),
        "highest_score": round(float(track["peak"]), 2),
        "alert": {"start": alert["start"].isoformat(), "end": alert["end"].isoformat(),
                  "status": alert["status"], "read": round(float(alert["actual"]), 1),
                  "expected": round(float(alert["expected"]), 1)},
    }  # fmt: skip
    text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    FILE.write_text(text, encoding="utf-8", newline="\n")

    view = slice(alert["start"] - pd.Timedelta(days=10), alert["end"] + pd.Timedelta(days=6))
    fig, ax = plt.subplots(figsize=(9, 3.6))
    days = wide.loc[view].index.tz_localize(None)
    expected = found.expected["pm25"][STATION].loc[view]
    ax.plot(days, expected, color=SECOND, ls=":", label="Expected from neighbours")
    ax.plot(days, wide.loc[view, STATION], color=ACCENT, label="This station")
    begin, end = (alert[k].tz_localize(None) for k in ("start", "end"))
    ax.axvspan(begin, end, color=SECOND, alpha=0.1, lw=0)
    ax.axvline(hour.tz_localize(None), color=SECOND, lw=1)
    ax.set_ylim(0)
    ax.annotate("flagged", (hour.tz_localize(None), ax.get_ylim()[1]), (4, -12),
                textcoords="offset points")  # fmt: skip
    ax.set_title(f"{names[STATION]}, {CITY}: PM2.5 in µg/m³, June 2026", pad=24)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=2, borderaxespad=0.2)
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%d %b"))
    save(fig, CHART)
    print(f"{names[STATION]}: score {out['z']} at {hour:%d %b %H:%M}")
