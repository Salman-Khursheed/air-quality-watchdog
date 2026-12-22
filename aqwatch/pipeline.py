"""The data steps behind the command line: download, clean and check."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from aqwatch.clean import LABELS, clean, load_hourly, sunniest_hour, to_wide
from aqwatch.config import (
    HISTORY_FILE,
    PROCESSED,
    RECENT_FILE,
    REPORTS,
    load_settings,
)
from aqwatch.download import download_file
from aqwatch.stations import load_stations

HOURLY_FILE = PROCESSED / "hourly.parquet"
KEEP = LABELS + ["ts", "pm25", "pm10", "pm25_bad", "pm10_bad"]


def write_json(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(content, indent=2, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def download_all() -> None:
    src = load_settings()["sources"]
    for name, dest in (("history", HISTORY_FILE), ("recent", RECENT_FILE)):
        r = download_file(src[f"{name}_url"], dest, src[f"{name}_min_bytes"])
        print(f"{name}: {r.bytes / 1e6:.0f} MB, {'unchanged' if r.skipped else 'downloaded'}")


def clean_history() -> None:
    """Write data/processed/hourly.parquet, one city at a time to keep memory low."""
    data = load_settings()["data"]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    quality, writer = {}, None
    for city in sorted(data["cities"]):
        df = load_hourly(
            HISTORY_FILE, [city], data["history_start"], "2100-01-01", data["pollutants"]
        )[KEEP]
        table = pa.Table.from_pandas(df, preserve_index=False)
        writer = writer or pq.ParquetWriter(HOURLY_FILE, table.schema, compression="zstd")
        writer.write_table(table)
        quality[city] = {
            "stations": int(df["station_id"].nunique()),
            "hours": len(df),
            **{f"{p}_invalid": int(df[f"{p}_bad"].sum()) for p in data["pollutants"]},
            **{f"{p}_missing": int(df[p].isna().sum()) for p in data["pollutants"]},
        }
        print(f"{city}: {quality[city]['stations']} stations, {len(df):,} hours")
    writer.close()
    totals = pd.DataFrame(quality).T.sum().astype(int).to_dict()
    write_json(
        REPORTS / "data_quality.json",
        {
            "command": "python -m aqwatch clean",
            "made_on": f"{datetime.now(UTC):%Y-%m-%d}",
            "from": data["history_start"],
            "rule": "values <= 0 or >= 985 µg/m³ are invalid",
            "note": "missing counts include the values removed as invalid",
            "total": totals,
            "cities": quality,
        },
    )


def load_city(city: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Cleaned hourly readings of one city."""
    rows = ds.field("city") == city
    zone = load_settings()["data"]["timezone"]
    if start:
        rows &= ds.field("ts") >= pd.Timestamp(start, tz=zone)
    if end:
        rows &= ds.field("ts") < pd.Timestamp(end, tz=zone)
    return ds.dataset(HOURLY_FILE).to_table(filter=rows).to_pandas()


def city_wide(df: pd.DataFrame, pollutant: str) -> pd.DataFrame:
    """Hour by station table without stations that never report this pollutant."""
    return to_wide(df, pollutant).dropna(axis=1, how="all")


def check_facts() -> dict:
    """Compare the facts this project was designed around with the files as they are now."""
    f = pq.ParquetFile(HISTORY_FILE)
    recent = pd.read_parquet(RECENT_FILE)
    tidy = clean(recent)
    per_city = tidy.groupby("city")["station_id"].nunique()
    big = per_city[per_city >= load_settings()["data"]["min_stations"]]
    known = set(load_stations()["station_id"])
    warmest = recent.groupby(recent["Timestamp"].dt.hour)["AT (°C)"].mean().idxmax()
    last = pd.to_datetime(
        max(
            f.metadata.row_group(i).column(4).statistics.max
            for i in range(f.metadata.num_row_groups)
        )
    )
    facts = {
        "history size, GB": (1.16, round(HISTORY_FILE.stat().st_size / 1e9, 2)),
        "history rows, million": (42.8, round(f.metadata.num_rows / 1e6, 1)),
        "history last day": ("2026-12-16", f"{last:%Y-%m-%d}"),
        "recent file size, MB": (17, round(RECENT_FILE.stat().st_size / 1e6)),
        "recent file stations": (589, int(tidy["station_id"].nunique())),
        "recent file days": (7, round((tidy.ts.max() - tidy.ts.min()).total_seconds() / 86400)),
        "cities with 5 or more stations": (22, len(big)),
        "Delhi stations": (59, int(big.get("Delhi", 0))),
        "Mumbai stations": (25, int(big.get("Mumbai", 0))),
        "Hyderabad stations": (14, int(big.get("Hyderabad", 0))),
        "Bengaluru stations": (11, int(big.get("Bengaluru", 0))),
        "sunniest hour": (12, sunniest_hour(recent)),
        "warmest hour": (14, int(warmest)),
        "cities missing from settings": (
            "none",
            ", ".join(sorted(set(big.index) - set(load_settings()["data"]["cities"]))) or "none",
        ),
    }
    report = {}
    for name, (expected, found) in facts.items():
        report[name] = {"expected": expected, "found": found, "same": expected == found}
        print(f"{'same   ' if expected == found else 'CHANGED'}  {name}: {found}"
              + ("" if expected == found else f" (was {expected})"))
    ours = tidy[tidy["city"].isin(load_settings()["data"]["cities"])]["station_id"].unique()
    lost = sorted(set(ours) - known)
    report["stations in our cities without coordinates"] = lost
    print(f"info     stations in our cities without coordinates: {', '.join(lost) or 'none'}")
    write_json(REPORTS / "source_check.json", {"command": "python -m aqwatch check", **report})
    return report
