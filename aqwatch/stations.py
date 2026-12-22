"""Station coordinates and the weights that decide how much each neighbour counts."""

import io
import os
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from aqwatch.config import STATIONS_FILE, load_settings

LAT_RANGE = (6, 38)
LON_RANGE = (68, 98)


def reject_outside_india(df: pd.DataFrame) -> pd.DataFrame:
    """Blank out coordinates that cannot be in India."""
    ok = df["lat"].between(*LAT_RANGE) & df["lon"].between(*LON_RANGE)
    return df.assign(lat=df["lat"].where(ok), lon=df["lon"].where(ok))


def load_stations(path: Path = STATIONS_FILE) -> pd.DataFrame:
    """Coordinates of every station that has them: station_id, lat, lon."""
    df = pd.read_csv(path, comment="#")[["station_id", "lat", "lon"]]
    return reject_outside_india(df).dropna().reset_index(drop=True)


def mark_moves(new: pd.DataFrame, old: pd.DataFrame, today: str) -> pd.DataFrame:
    """Add `moved_on`: the day we first saw a station more than 1 km from where it used to be."""
    before = old.set_index("station_id").reindex(new["station_id"])
    km = distance_km(*(t[c].to_numpy(float) for t in (before, new) for c in ("lat", "lon")))
    moved = km > load_settings()["method"]["moved_km"]
    known = before["moved_on"].astype(object).to_numpy()
    return new.assign(moved_on=np.where(moved, today, known))


def load_moves(path: Path = STATIONS_FILE) -> dict[str, str]:
    """Stations that moved, with the day their history starts again."""
    df = pd.read_csv(path, comment="#").dropna(subset=["moved_on"])
    return dict(zip(df["station_id"], df["moved_on"], strict=True))


def restart_moved(df: pd.DataFrame, moves: dict[str, str]) -> pd.DataFrame:
    """Forget what a station read before it moved: it was measuring somewhere else."""
    df = df.copy()
    for station, day in moves.items():
        old = (df["station_id"] == station) & (df["ts"] < pd.Timestamp(day, tz=df["ts"].dt.tz))
        df.loc[old, ["pm25", "pm10"]] = np.nan
        df.loc[old, ["pm25_bad", "pm10_bad"]] = False
    return df


def fetch_coordinates(path: Path = STATIONS_FILE) -> int:
    """Rebuild the committed coordinates file. Needs XKDR_API_KEY in the environment."""
    key = os.environ.get("XKDR_API_KEY")
    if not key:
        raise RuntimeError("Set XKDR_API_KEY first. Free keys: https://airquality.xkdr.org/signup")
    r = requests.get(
        load_settings()["sources"]["coordinates_url"] + "/stations",
        params={"format": "csv"},
        headers={"Authorization": f"Bearer {key}"},
        timeout=60,
    )
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.content.decode("utf-8")))
    df = df.rename(columns={"latitude": "lat", "longitude": "lon", "city_name": "city"})
    df = reject_outside_india(df).dropna(subset=["lat", "lon"]).sort_values("station_id")
    if path.exists():
        df = mark_moves(df, pd.read_csv(path, comment="#"), f"{date.today()}")
    else:
        df["moved_on"] = None
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# Source: India Air Quality Database, XKDR Forum. Fetched {date.today()}.\n")
        f.write("# Patnaik, A. (2026), doi:10.5281/zenodo.24869180. Licence: CC BY 4.0.\n")
        columns = ["station_id", "station_name", "city", "source", "lat", "lon", "moved_on"]
        df[columns].to_csv(f, index=False, lineterminator="\n")
    return len(df)


def distance_km(lat1, lon1, lat2, lon2):
    """Great-circle distance. Works on numbers and arrays."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def distance_table(city_df: pd.DataFrame) -> pd.DataFrame:
    """Distance in km between every pair of stations; missing where coordinates are unknown."""
    lat, lon = (city_df[c].to_numpy(dtype=float) for c in ("lat", "lon"))
    km = distance_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    ids = city_df["station_id"].to_numpy()
    return pd.DataFrame(km, index=ids, columns=ids)


def neighbour_weights(city_df: pd.DataFrame) -> pd.DataFrame:
    """Weight = 1 / (distance in km + 2). A station is never its own neighbour."""
    km = distance_table(city_df)
    w = 1 / (km.to_numpy() + load_settings()["method"]["distance_offset_km"])
    pairs = w[np.triu_indices(len(w), 1)]
    pairs = pairs[~np.isnan(pairs)]
    w = np.where(np.isnan(w), np.median(pairs) if len(pairs) else 1.0, w)
    np.fill_diagonal(w, 0.0)
    return pd.DataFrame(w, index=km.index, columns=km.columns)


def equal_weights(ids) -> pd.DataFrame:
    w = np.ones((len(ids), len(ids)))
    np.fill_diagonal(w, 0.0)
    return pd.DataFrame(w, index=ids, columns=ids)
