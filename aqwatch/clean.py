"""Turn the source files into tidy hourly tables."""

from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from aqwatch.config import load_settings

RAW_NAMES = {
    "Station ID": "station_id",
    "City": "city",
    "State": "state",
    "Station Name": "station_name",
    "Timestamp": "ts",
    "PM2.5 (µg/m³)": "pm25",
    "PM10 (µg/m³)": "pm10",
    "WS (m/s)": "ws",
    "WD (deg)": "wd",
    "RH (%)": "rh",
}
LABELS = ["station_id", "city", "state", "station_name"]
POLLUTANTS = ["pm25", "pm10"]
WEATHER = ["ws", "wd", "rh"]


def clean_values(values: Iterable[float]) -> pd.Series:
    """Replace impossible concentrations with missing values."""
    limits = load_settings()["data"]
    v = pd.Series(values, dtype="float64")
    return v.where((v > limits["invalid_low"]) & (v < limits["invalid_high"]))


def fix_timezone(ts: pd.Series) -> pd.Series:
    """The source labels Indian time as UTC. Swap the label; do not move the clock."""
    zone = load_settings()["data"]["timezone"]
    if ts.dt.tz is not None:
        ts = ts.dt.tz_localize(None)
    return ts.dt.tz_localize(zone)


def clean(raw: pd.DataFrame, pollutants: list[str] = POLLUTANTS) -> pd.DataFrame:
    """Rename columns, fix the time label and remove invalid values.

    `<pollutant>_bad` marks readings that were present but impossible.
    """
    wanted = [k for k, v in RAW_NAMES.items() if v not in POLLUTANTS or v in pollutants]
    if missing := [c for c in wanted if c not in raw.columns]:
        raise ValueError(f"The source file has lost these columns: {', '.join(missing)}")
    df = raw[wanted].rename(columns=RAW_NAMES)
    df["ts"] = fix_timezone(df["ts"])
    for p in pollutants:
        tidy = clean_values(df[p].to_numpy())
        df[f"{p}_bad"] = df[p].notna().to_numpy() & tidy.isna().to_numpy()
        df[p] = tidy.to_numpy(dtype="float32")
    df[WEATHER] = df[WEATHER].astype("float32")
    return df.reset_index(drop=True)


def load_hourly(
    path: Path, cities: list[str], start: str, end: str, pollutants: list[str]
) -> pd.DataFrame:
    """Read only the needed columns, cities and dates. `end` is not included."""
    present = pq.read_schema(path).names
    columns = [k for k, v in RAW_NAMES.items() if v not in POLLUTANTS or v in pollutants]
    if missing := [c for c in columns if c not in present]:
        raise ValueError(f"The source file has lost these columns: {', '.join(missing)}")
    rows = (
        ds.field("City").isin(cities)
        & (ds.field("Timestamp") >= pd.Timestamp(start, tz="UTC"))
        & (ds.field("Timestamp") < pd.Timestamp(end, tz="UTC"))
    )
    raw = ds.dataset(path).to_table(columns=columns, filter=rows).to_pandas()
    out = clean(raw, pollutants).drop_duplicates(["station_id", "ts"], keep="last")
    return out.sort_values(["station_id", "ts"], ignore_index=True)


def to_hourly(df_15min: pd.DataFrame) -> pd.DataFrame:
    """Average cleaned 15-minute readings. An hour needs at least 3 of its 4 readings."""
    df = df_15min.assign(ts=df_15min["ts"].dt.floor("h"))
    values = [c for c in POLLUTANTS + WEATHER if c in df]
    flags = [f"{p}_bad" for p in POLLUTANTS if p in df]
    grouped = df.groupby(["station_id", "ts"], sort=True)
    out = grouped[values].mean().where(grouped[values].count() >= 3)
    out[flags] = grouped[flags].sum() >= 3
    names = df.drop_duplicates("station_id", keep="last").set_index("station_id")[LABELS[1:]]
    out = out.reset_index().join(names, on="station_id")
    return out[LABELS + ["ts"] + values + flags].astype({v: "float32" for v in values})


def sunniest_hour(raw: pd.DataFrame) -> int:
    """Hour of day with the strongest average sunlight. Midday means the clock is Indian time."""
    return int(raw.groupby(raw["Timestamp"].dt.hour)["SR (W/mt2)"].mean().idxmax())


def to_wide(df: pd.DataFrame, value: str, index: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    """One column per station, one row per hour, with every hour present."""
    wide = df.pivot(index="ts", columns="station_id", values=value)
    if index is None:
        index = pd.date_range(wide.index.min(), wide.index.max(), freq="h", name="ts")
    wide = wide.reindex(index)
    if value.endswith("_bad"):
        return wide.eq(True)
    return wide.astype(np.float32)
