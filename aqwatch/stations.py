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
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# Source: India Air Quality Database, XKDR Forum. Fetched {date.today()}.\n")
        f.write("# Patnaik, A. (2026), doi:10.5281/zenodo.24869180. Licence: CC BY 4.0.\n")
        columns = ["station_id", "station_name", "city", "source", "lat", "lon"]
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
