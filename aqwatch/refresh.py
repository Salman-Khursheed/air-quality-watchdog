"""Bring the published files up to date with the newest readings."""

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from aqwatch import pipeline, store
from aqwatch.clean import LABELS, clean, load_hourly, to_hourly
from aqwatch.config import (
    HISTORY_FILE,
    LIVE,
    PROCESSED,
    RECENT_FILE,
    SAMPLE,
    load_settings,
)
from aqwatch.download import download_file, remote_etag
from aqwatch.stations import load_moves, restart_moved

CURRENT = PROCESSED / "app"
NEW = PROCESSED / "app_new"
HOUR = pd.Timedelta(hours=1)
SAMPLE_CITIES = ["Jaipur", "Jodhpur", "Kolkata"]


def station_names(*tables: pd.DataFrame) -> pd.DataFrame:
    """Name, city and state of each station. Later tables win."""
    every = pd.concat([t[LABELS] for t in tables], ignore_index=True)
    return every.drop_duplicates("station_id", keep="last").reset_index(drop=True)


def merge_hours(stored: pd.DataFrame, new: pd.DataFrame, days: int) -> pd.DataFrame:
    """Join stored and new hours. A new reading wins; a missing one never wipes a stored one."""
    keys = ["station_id", "ts"]
    both = pd.concat([stored.assign(new=0), new[stored.columns].assign(new=1)], ignore_index=True)
    both["empty"] = both[["pm25", "pm10"]].isna().all(axis=1)
    both["empty"] &= ~both["pm25_bad"] & ~both["pm10_bad"]
    both = both.sort_values([*keys, "empty", "new"], ascending=[True, True, False, True])
    out = both.drop_duplicates(keys, keep="last")[stored.columns]
    first = out["ts"].max() - pd.Timedelta(days=days) + HOUR
    return out[out["ts"] >= first].reset_index(drop=True)


def missing_hours(stored_end: pd.Timestamp, new_start: pd.Timestamp) -> tuple | None:
    """The first and last hour between stored and new data that neither of them has."""
    if new_start <= stored_end + HOUR:
        return None
    return stored_end + HOUR, new_start - HOUR


def fill_from_history(first: pd.Timestamp, last: pd.Timestamp) -> pd.DataFrame:
    """Read a stretch of hours from the full history file."""
    s = load_settings()
    src, data = s["sources"], s["data"]
    download_file(src["history_url"], HISTORY_FILE, src["history_min_bytes"])
    return load_hourly(
        HISTORY_FILE, data["cities"], f"{first:%Y-%m-%d %H:%M}", f"{last + HOUR:%Y-%m-%d %H:%M}",
        data["pollutants"],
    )  # fmt: skip


def read_recent(path: Path) -> pd.DataFrame:
    """The 7-day file as hourly readings of our cities."""
    df = clean(pd.read_parquet(path))
    df = df[df["city"].isin(load_settings()["data"]["cities"])]
    if df.empty:
        raise store.BadData("The recent file has no readings from our cities.")
    return to_hourly(df)


def update(old: dict, recent: pd.DataFrame, etag: str, fill=fill_from_history, **kw) -> dict:
    """The next version of every file, from the current one and the newest readings."""
    days = load_settings()["app"]["history_days"]
    stored, extra = old["history"], []
    seen = recent.dropna(subset=["pm25", "pm10"], how="all")["ts"]
    cutoff = seen.min()
    if gap := missing_hours(stored["ts"].max(), cutoff):
        extra = [fill(*gap)]
        cutoff = gap[0]
        print(f"filled {gap[0]} to {gap[1]} from the full history")
    history = stored
    for table in (*extra, recent):
        history = merge_hours(history, table, days)
    history = restart_moved(history, load_moves())
    names = station_names(old["stations"], *extra, recent)
    names = names[names["station_id"].isin(history["station_id"])]
    return store.build_app_data(history, names, old["tracks"], cutoff, etag, **kw)


def replace_if_good(data: dict, new: Path, current: Path) -> None:
    """Save to `new`, check it, and only then let it take the place of `current`."""
    if new.exists():
        shutil.rmtree(new)
    store.save(data, new)
    store.validate(new, current if (current / "status.json").exists() else None)
    if current.exists():
        shutil.rmtree(current)
    new.replace(current)


def write_live_status(status: dict) -> None:
    LIVE.mkdir(parents=True, exist_ok=True)
    text = json.dumps(status, indent=2, ensure_ascii=False) + "\n"
    (LIVE / "status.json").write_text(text, encoding="utf-8", newline="\n")


def rebuild() -> None:
    """Make the published files from the full history, as for the very first time."""
    if not pipeline.HOURLY_FILE.exists():
        pipeline.download_all()
        pipeline.clean_history()
    if not pipeline.TRACKS_FILE.exists():
        pipeline.detect_history()
    s = load_settings()
    end = pd.Timestamp(s["splits"]["test"][1])
    cities = [pipeline.load_city(c, f"{end - pd.Timedelta(days=300):%Y-%m-%d}")
              for c in s["data"]["cities"]]  # fmt: skip
    hours = pd.concat(cities, ignore_index=True)
    first = hours["ts"].max() - pd.Timedelta(days=s["app"]["history_days"]) + HOUR
    hours = hours[hours["ts"] >= first]
    tracks = pd.read_parquet(pipeline.TRACKS_FILE)
    history = hours[store.COLUMNS["history"]]
    after = hours["ts"].max() + HOUR  # every alert so far is already in the tracks
    replace_if_good(
        store.build_app_data(history, station_names(hours), tracks, after), NEW, CURRENT
    )


def refresh(force: bool = False, from_history: bool = False) -> bool:
    """Update data/processed/app. Returns False when there was nothing new to do."""
    if from_history or not (CURRENT / "status.json").exists():
        rebuild()
    src = load_settings()["sources"]
    old = store.load_folder(CURRENT)
    etag = remote_etag(src["recent_url"])
    if etag and etag == old["status"]["source_etag"] and not force:
        print("The source has not changed. Nothing to do.")
        return False
    download_file(src["recent_url"], RECENT_FILE, src["recent_min_bytes"])
    data = update(old, read_recent(RECENT_FILE), etag)
    replace_if_good(data, NEW, CURRENT)
    write_live_status(data["status"])
    print(f"{data['status']['reporting']} stations, data up to {data['status']['data_up_to']}")
    return True


def make_sample() -> None:
    """Cut the bundled sample of a few cities out of the current files."""
    d = store.load_folder(CURRENT)
    ids = set(d["stations"][d["stations"]["city"].isin(SAMPLE_CITIES)]["station_id"])
    out = {n: d[n][d[n]["station_id"].isin(ids)].reset_index(drop=True) for n in store.TABLES}
    s = out["stations"]
    counts = {p: s[f"status_{p}"].value_counts().to_dict() for p in ("pm25", "pm10")}
    live = out["history"].dropna(subset=["pm25", "pm10"], how="all")
    day = live["ts"] > live["ts"].max() - pd.Timedelta(days=1)
    out["status"] = d["status"] | {
        "stations": len(s), "counts": counts, "source_etag": "",
        "reporting": int(live[day]["station_id"].nunique()),
        "warnings": {c: w for c, w in d["status"]["warnings"].items() if c in SAMPLE_CITIES},
    }  # fmt: skip
    store.save(out, SAMPLE)
    print(f"{np.sum([f.stat().st_size for f in SAMPLE.iterdir()]) / 1e6:.1f} MB in {SAMPLE.name}")
