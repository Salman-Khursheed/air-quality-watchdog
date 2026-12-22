"""Checks against the real world: the strongest alerts, US Embassy monitors and city averages."""

import io
import os

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import requests

from aqwatch.charts import ACCENT, CONTEXT, GRID, SECOND, plt, save
from aqwatch.config import RAW, REPORTS, STATIONS_FILE, load_settings
from aqwatch.detect import WINDOW
from aqwatch.explore import load_names
from aqwatch.gaps import compute_gaps, normal_gap
from aqwatch.pipeline import ALERTS_FILE, city_wide, load_city, write_json
from aqwatch.stations import distance_km, equal_weights, load_stations

REVIEW_FILE = REPORTS / "real_alerts_review.csv"
IMAGES = REPORTS / "images"
EMBASSY = {"DS1010001": "Delhi", "DS1010002": "Chennai", "DS1010003": "Kolkata",
           "DS1010004": "Mumbai", "DS1010005": "Hyderabad"}  # fmt: skip
YEARS = (2023, 2024, 2025, 2026)
ZONE = "Asia/Kolkata"


# ---------------------------------------------------------------- the strongest alerts


def strongest_alerts(n: int = 30) -> pd.DataFrame:
    """The strongest LOW and HIGH alerts on PM2.5 that began in 2026, at most one per station."""
    a = pd.read_parquet(ALERTS_FILE)
    a = a[(a.pollutant == "pm25") & a.code.isin(["LOW", "HIGH"])]
    a = a[(a.start >= pd.Timestamp("2026-01-01", tz=ZONE)) & a.expected.notna()]
    a = a.sort_values("severity", ascending=False).drop_duplicates("station_id").head(n)
    names = load_names()
    return a.assign(station=a.station_id.map(names), number=range(1, len(a) + 1))


def plot_alerts(alerts: pd.DataFrame, per_page: int = 6) -> None:
    """Each alert with its neighbours, daily medians, so that a person can judge it."""
    for page in range(0, len(alerts), per_page):
        part = alerts.iloc[page : page + per_page]
        fig, axes = plt.subplots(3, 2, figsize=(13, 11), layout="constrained")
        for ax in axes.flat[len(part) :]:
            ax.set_visible(False)
        for ax, a in zip(axes.flat, part.itertuples(), strict=False):
            from_, to = a.start - pd.Timedelta(days=45), a.end + pd.Timedelta(days=30)
            wide = city_wide(load_city(a.city, "2025-06-01"), "pm25")
            gaps = compute_gaps(wide, equal_weights(wide.columns))
            normal = normal_gap(gaps["gap"][[a.station_id]], WINDOW)[a.station_id].asof(a.start)
            expected = np.expm1(gaps["neighbours"][a.station_id] + normal)
            day = wide.loc[from_:to].resample("D").median()
            ax.axvspan(a.start, a.end, color=GRID, lw=0)
            ax.plot(day.index, day.drop(columns=a.station_id), color=CONTEXT, lw=0.8)
            ax.plot(day.index, expected.loc[from_:to].resample("D").median(), color=SECOND, lw=1.6)
            ax.plot(day.index, day[a.station_id], color=ACCENT)
            ax.set_ylim(0, np.nanpercentile(day.to_numpy(), 98) * 1.25)
            ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=6))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
            ax.set_title(f"{a.number}. {a.station}: {a.code} from {a.start:%d %b}", fontsize=10)
        fig.suptitle(
            "Daily median PM2.5, µg/m³. Green: this station. Orange: expected. "
            "Grey: other stations in the city. Shaded: the alert.",
            x=0.01, ha="left", fontsize=11,
        )  # fmt: skip
        save(fig, IMAGES / f"real_alerts_{page // per_page + 1}.png")


def update_review(alerts: pd.DataFrame) -> pd.DataFrame:
    """Write the review table, keeping verdicts already recorded for the same alert."""
    out = pd.DataFrame({
        "number": alerts.number, "station_id": alerts.station_id, "station": alerts.station,
        "code": alerts.code, "start": alerts.start.dt.strftime("%Y-%m-%d"),
        "end": alerts.end.dt.strftime("%Y-%m-%d"), "severity": alerts.severity.round(2),
        "read": alerts.actual.round(1), "expected": alerts.expected.round(1),
    })  # fmt: skip
    if REVIEW_FILE.exists():
        old = pd.read_csv(REVIEW_FILE)[["station_id", "code", "start", "verdict", "reason"]]
        out = out.merge(old, on=["station_id", "code", "start"], how="left")
    else:
        out = out.assign(verdict=None, reason=None)
    out.to_csv(REVIEW_FILE, index=False, lineterminator="\n")
    return out


# ---------------------------------------------------------------- embassy monitors


def fetch_embassy() -> None:
    """Download embassy readings once. Needs XKDR_API_KEY unless the files are already there."""
    folder = RAW / "embassy"
    folder.mkdir(parents=True, exist_ok=True)
    for station in EMBASSY:
        for year in YEARS:
            target = folder / f"{station}_{year}.csv"
            if target.exists():
                continue
            key = os.environ.get("XKDR_API_KEY")
            if not key:
                raise RuntimeError("Set XKDR_API_KEY to download the embassy readings.")
            r = requests.get(
                load_settings()["sources"]["coordinates_url"] + "/measurements",
                params={"station": station, "parameter": "PM2.5", "format": "csv",
                        "start": f"{year}-01-01", "end": f"{year}-12-31"},
                headers={"Authorization": f"Bearer {key}"}, timeout=120,
            )  # fmt: skip
            r.raise_for_status()
            pd.read_csv(io.BytesIO(r.content))  # fails here if the answer is not a table
            target.write_bytes(r.content)


def embassy_to_local_hour(stamps: pd.Series) -> pd.Series:
    """Embassy stamps are UTC at half past. Adding 5:30 gives a whole hour in India."""
    t = pd.to_datetime(stamps).dt.tz_localize("UTC")
    return t.dt.tz_convert(ZONE).dt.round("h")


def compare_with_embassy() -> dict:
    """How close is the neighbours' estimate to an independent monitor at the same place?"""
    places = pd.read_csv(STATIONS_FILE, comment="#").set_index("station_id")
    known = load_stations().set_index("station_id")
    out = {}
    for monitor, city in EMBASSY.items():
        files = [RAW / "embassy" / f"{monitor}_{y}.csv" for y in YEARS]
        e = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
        e = e[(e.value > 0) & (e.value < load_settings()["data"]["invalid_high"])]
        truth = pd.Series(e.value.to_numpy(float), index=embassy_to_local_hour(e.collected_at))
        truth = truth.groupby(level=0).mean()
        wide = city_wide(load_city(city, "2023-01-01"), "pm25")
        near = known.reindex(wide.columns)
        lat, lon = places.loc[monitor, ["lat", "lon"]]
        km = distance_km(lat, lon, near.lat.to_numpy(float), near.lon.to_numpy(float))
        w = 1 / (km + load_settings()["method"]["distance_offset_km"])
        w = np.where(np.isnan(w), np.nanmedian(w), w)
        # add the monitor as an extra station that never reports, and ask what the others suggest
        ids = [*wide.columns, monitor]
        weights = pd.DataFrame(0.0, index=ids, columns=ids)
        weights.loc[monitor, wide.columns] = w
        estimate = np.expm1(compute_gaps(wide.assign(**{monitor: np.nan}), weights)["neighbours"])
        both = pd.concat({"estimate": estimate[monitor], "truth": truth}, axis=1).dropna()
        daily = both.resample("D").mean()[both["truth"].resample("D").count() >= 18]
        gap = both.estimate - both.truth
        out[city] = {
            "hours": len(both),
            "first": f"{both.index[0]:%Y-%m-%d}",
            "last": f"{both.index[-1]:%Y-%m-%d}",
            "correlation_hourly": round(float(both.corr().iloc[0, 1]), 3),
            "correlation_daily": round(float(daily.corr().iloc[0, 1]), 3),
            "embassy_mean": round(float(both.truth.mean()), 1),
            "average_gap": round(float(gap.mean()), 1),
            "average_size_of_gap": round(float(gap.abs().mean()), 1),
            "nearest_station_km": round(float(np.nanmin(km)), 1),
        }
    return out


# ---------------------------------------------------------------- city averages


def flagged_hours(wide: pd.DataFrame, alerts: pd.DataFrame) -> pd.DataFrame:
    """True where a station is inside one of the given alerts."""
    out = pd.DataFrame(False, index=wide.index, columns=wide.columns)
    for a in alerts.itertuples():
        if a.station_id in out:
            out.loc[a.start : a.end, a.station_id] = True
    return out


def city_average_effect(wide: pd.DataFrame, alerts: pd.DataFrame) -> pd.DataFrame:
    """Daily city average with every station, and without the stations flagged that day."""
    day = wide.resample("D").mean().where(wide.resample("D").count() >= 12)
    off = flagged_hours(wide, alerts).resample("D").mean() >= 0.5
    kept = day.where(~off)
    return pd.DataFrame({
        "all": day.mean(axis=1), "kept": kept.mean(axis=1),
        "stations": day.notna().sum(axis=1), "flagged": (off & day.notna()).sum(axis=1),
    })  # fmt: skip


def average_effects() -> dict:
    """Effect of leaving out probably faulty stations in 2026, for each city."""
    alerts = pd.read_parquet(ALERTS_FILE)
    a = alerts[(alerts.pollutant == "pm25") & (alerts.status == "PROBABLY FAULTY")]
    cities, days = {}, []
    for city in load_settings()["data"]["cities"]:
        e = city_average_effect(city_wide(load_city(city, "2026-01-01"), "pm25"), a[a.city == city])
        e = e[(e.stations - e.flagged) >= 3]
        change = (e.kept / e["all"] - 1) * 100
        cities[city] = {
            "days": len(e),
            "days_with_a_flag_pct": round(100 * float((e.flagged > 0).mean()), 1),
            "year_average": round(float(e["all"].mean()), 1),
            "year_average_without": round(float(e.kept.mean()), 1),
            "largest_day_change_pct": round(float(change.loc[change.abs().idxmax()]), 1),
        }
        days.append(e.assign(city=city, change_pct=change))
    top = pd.concat(days).sort_values("change_pct", key=abs, ascending=False)
    top = top.reset_index().drop_duplicates("city").head(8)
    return {
        "note": "Stations with a PROBABLY FAULTY alert covering at least half of the day are left "
        "out. Days with fewer than 3 stations left are skipped. Only LOW, STUCK and IMPOSSIBLE "
        "readings can be PROBABLY FAULTY, so leaving them out mostly raises an average.",
        "cities": cities,
        "largest_single_days": [
            {"city": r.city, "day": f"{r.ts:%Y-%m-%d}", "all_stations": round(r.all_, 1),
             "without_flagged": round(r.kept, 1), "change_pct": round(r.change_pct, 1),
             "stations": int(r.stations), "flagged": int(r.flagged)}
            for r in top.rename(columns={"all": "all_"}).itertuples()
        ],
    }  # fmt: skip


def review() -> None:
    fetch_embassy()
    alerts = strongest_alerts()
    table = update_review(alerts)
    plot_alerts(alerts)
    done = table.verdict.dropna()
    write_json(REPORTS / "realworld.json", {
        "command": "python -m aqwatch review",
        "review": {
            "alerts": len(table), "reviewed": len(done),
            "counts": {k: int(v) for k, v in done.value_counts().items()},
            "by_code": {f"{c} {v}": int(n) for (c, v), n in
                        table.groupby(["code", "verdict"]).size().items()},
            "note": "One reviewer's judgement from charts. Not confirmed with station operators.",
        },
        "embassy": compare_with_embassy(),
        "city_averages": average_effects(),
    })  # fmt: skip
    print(f"reviewed {len(done)} of {len(table)} alerts")
