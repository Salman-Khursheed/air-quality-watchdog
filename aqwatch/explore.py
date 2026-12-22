"""Describe the cleaned data: writes reports/data_overview.md with its charts and numbers."""

import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from aqwatch.charts import ACCENT, CONTEXT, INK, bars, plt, save
from aqwatch.config import REPORTS, load_settings
from aqwatch.pipeline import city_wide, load_city, write_json
from aqwatch.rules import check_stuck

IMAGES = REPORTS / "images"
EVENT = ("Delhi", "2026-11-06", "2026-11-11", "Diwali night, 8 November 2026")


def explore() -> None:
    s = load_settings()
    missing, stuck, counts = {}, [], {}
    for city in s["data"]["cities"]:
        wide = city_wide(load_city(city), "pm25")
        reporting = wide.loc[wide.index[-1] - pd.Timedelta(days=30) :].notna().any()
        counts[city] = int(reporting.sum())
        started = wide.notna().cummax()  # count gaps only after a station's first reading
        gone = (wide.isna() & started).groupby(wide.index.year).sum().sum(axis=1)
        missing[city] = (gone / started.groupby(wide.index.year).sum().sum(axis=1) * 100).round(1)
        runs = check_stuck(wide)
        stuck.append(
            runs.assign(city=city, hours=(runs.end - runs.start).dt.total_seconds() / 3600 + 1)
        )
    missing = pd.DataFrame(missing).T
    stuck = pd.concat(stuck, ignore_index=True).sort_values("hours", ascending=False)
    counts = pd.Series(counts).sort_values(ascending=False)

    fig, ax = plt.subplots(figsize=(7.5, 6))
    bars(ax, counts.index, counts.to_numpy())
    ax.set_title("Stations reporting PM2.5 in the last 30 days")
    save(fig, IMAGES / "stations_per_city.png")

    order = missing.mean(axis=1).sort_values(ascending=False).index
    grid = missing.loc[order]
    fig, ax = plt.subplots(figsize=(7.5, 7))
    ramp = plt.matplotlib.colors.LinearSegmentedColormap.from_list("m", ["#EAF3F2", "#00494A"])
    ax.imshow(grid, cmap=ramp, aspect="auto", vmin=0, vmax=60)
    ax.set_xticks(range(grid.shape[1]), [f"{y}*" if y == 2022 else str(y) for y in grid.columns])
    ax.set_yticks(range(len(grid)), grid.index)
    ax.grid(visible=False)
    for i, j in np.ndindex(grid.shape):
        v = grid.iat[i, j]
        ax.text(j, i, f"{v:.0f}%", ha="center", va="center", color="white" if v > 28 else INK)
    ax.set_title("Share of hours without a valid PM2.5 reading")
    ax.set_xlabel("* from June 2022")
    save(fig, IMAGES / "missing_hours.png")

    top = stuck.head(12)
    names = load_names()
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    bars(ax, [f"{names[r.station_id]} ({r.start:%b %Y})" for r in top.itertuples()],
         top.hours.astype(int).to_numpy(), [f"{h / 24:.0f} days" for h in top.hours])  # fmt: skip
    ax.set_title("Longest runs of one unchanged PM2.5 value")
    ax.set_xlabel("hours")
    save(fig, IMAGES / "longest_stuck.png")

    city, a, b, title = EVENT
    wide = city_wide(load_city(city, a, b), "pm25")
    middle = wide.median(axis=1)
    peak = middle.idxmax()
    fig, ax = plt.subplots(figsize=(7.5, 4))
    ax.plot(wide.index, wide, color=CONTEXT, lw=0.7, alpha=0.8)
    ax.plot(middle.index, middle, color=ACCENT)
    ax.plot([], [], color=CONTEXT, label="one station")
    ax.plot([], [], color=ACCENT, label="city median")
    ax.legend(loc="upper left")
    ax.xaxis.set_major_locator(mdates.DayLocator(tz=wide.index.tz))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b", tz=wide.index.tz))
    ax.set_ylabel("PM2.5, µg/m³")
    ax.set_title(f"{city}: stations rise and fall together ({title})")
    ax.annotate(f"{middle.max():.0f} at {peak:%H:%M}", (peak, middle.max()), (8, 6),
                textcoords="offset points", color=INK)  # fmt: skip
    save(fig, IMAGES / "city_wide_event.png")

    eve = middle.loc[: peak - pd.Timedelta(hours=1)].iloc[-24:].min()
    rose = wide.loc[peak - pd.Timedelta(hours=8) : peak]
    up = (rose.max() > 1.5 * rose.iloc[0])[rose.iloc[0].notna()]
    year = missing[2026]
    facts = {
        "command": "python -m aqwatch explore",
        "stations_reporting": int(counts.sum()),
        "delhi_share_of_stations_pct": round(100 * counts["Delhi"] / counts.sum(), 1),
        "missing_2026_best": [year.idxmin(), float(year.min())],
        "missing_2026_worst": [year.idxmax(), float(year.max())],
        "stuck_runs": len(stuck),
        "stuck_stations": int(stuck.station_id.nunique()),
        "longest_stuck_hours": int(stuck.hours.iloc[0]),
        "longest_stuck_station": names[stuck.station_id.iloc[0]],
        "event_low": round(float(eve)),
        "event_peak": round(float(middle.max())),
        "event_share_rising_pct": round(100 * float(up.mean())),
        "missing_by_city_and_year_pct": {c: {str(y): v for y, v in r.items()}
                                         for c, r in missing.to_dict("index").items()},
    }  # fmt: skip
    write_json(REPORTS / "data_overview.json", facts)
    text = f"""# What the data looks like

Made by `python -m aqwatch explore`. The numbers are in `data_overview.json`.

## Three findings

1. **Gaps are common and uneven.** So far in 2026, {year.idxmin()} is missing {year.min():.1f}% of its
   PM2.5 hours and {year.idxmax()} is missing {year.max():.1f}%.
2. **Sensors do freeze.** Since June 2022, {stuck.station_id.nunique()} stations have repeated one PM2.5
   value for 6 hours or longer, {len(stuck):,} times in all. The longest run lasted
   {stuck.hours.iloc[0]:.0f} hours at {names[stuck.station_id.iloc[0]]}.
3. **Stations in a city move together.** On Diwali night 2026 Delhi's median rose from
   {eve:.0f} to {middle.max():.0f} µg/m³, and {100 * up.mean():.0f}% of its stations rose by more than half
   in the eight hours before the peak. Comparing a station with its neighbours cancels out events like this.

## Stations per city

{counts.sum()} stations in {len(counts)} cities reported PM2.5 in the last 30 days. Delhi alone has {counts["Delhi"]}.

![Stations per city](images/stations_per_city.png)

## Missing hours

Counted from each station's first reading.

![Missing hours by city and year](images/missing_hours.png)

## Longest stuck runs

![Longest stuck runs](images/longest_stuck.png)

## A city-wide event

![Delhi on Diwali night](images/city_wide_event.png)
"""
    (REPORTS / "data_overview.md").write_text(text, encoding="utf-8", newline="\n")
    print({k: v for k, v in facts.items() if k != "missing_by_city_and_year_pct"})


def load_names() -> dict[str, str]:
    """Short station names: the place, without the operator."""
    out = {}
    for city in load_settings()["data"]["cities"]:
        df = load_city(city, "2022-06-01")[["station_id", "station_name"]].drop_duplicates(
            "station_id"
        )
        out |= dict(zip(df.station_id, df.station_name.str.rsplit(" - ", n=1).str[0], strict=True))
    return out
