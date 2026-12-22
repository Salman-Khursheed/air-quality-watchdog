"""Build, check, save and load the small files the web app reads."""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests

from aqwatch.clean import to_wide
from aqwatch.config import SAMPLE, load_settings
from aqwatch.detect import current_status, detect
from aqwatch.stations import equal_weights, load_stations

TABLES = ("stations", "recent", "alerts", "history", "tracks")
APP_TABLES = ("stations", "recent", "alerts")
COLUMNS = {
    "stations": ["station_id", "station_name", "city", "state", "lat", "lon"],
    "recent": ["station_id", "ts", "pm25", "pm10", "expected_pm25", "expected_pm10"],
    "alerts": ["station_id", "city", "pollutant", "code", "status", "start", "end", "open",
               "severity", "expected", "actual", "evidence"],
    "history": ["station_id", "ts", "pm25", "pm10", "pm25_bad", "pm10_bad"],
    "tracks": ["station_id", "city", "pollutant", "kind", "code", "opened", "start", "end", "open",
               "normal", "scale", "peak", "latest", "expected", "actual"],
}  # fmt: skip


class BadData(RuntimeError):
    """New files failed a check and must not replace the ones in use."""


@dataclass(frozen=True)
class AppData:
    stations: pd.DataFrame
    recent: pd.DataFrame
    alerts: pd.DataFrame
    status: dict
    problem: str = ""  # why the bundled sample is shown instead, if it is


# ---------------------------------------------------------------- build


def readings_of(history: pd.DataFrame, ids: list[str], index: pd.DatetimeIndex) -> dict:
    """The hour by station tables of some stations, over a fixed range of hours."""
    part = history[history["station_id"].isin(ids)]
    out = {}
    for p in ("pm25", "pm10"):
        wide = to_wide(part, p, index)
        out[p] = wide.dropna(axis=1, how="all")
        out[f"{p}_bad"] = to_wide(part, f"{p}_bad", index)
    return out


def _one_city(job: tuple):
    city, history, prior, cutoff, index, settings = job
    ids = sorted(history["station_id"].unique())
    readings, weights = readings_of(history, ids, index), equal_weights(ids)
    found = detect(readings, weights, settings, prior, cutoff)
    status, warnings = current_status(readings, weights, found, settings)
    recent = index[index > index[-1] - pd.Timedelta(days=settings["app"]["recent_days"])]
    parts = {}
    for p in ("pm25", "pm10"):
        shown = found.expected.get(p, pd.DataFrame(index=index)).reindex(columns=ids)
        for name, wide in ((p, readings[p].reindex(columns=ids)), (f"expected_{p}", shown)):
            wide = wide.rename_axis(index="ts", columns="station_id").loc[recent]
            parts[name] = wide.stack(future_stack=True).astype("float32").round(1)
    table = pd.concat(parts, axis=1).reset_index()
    return (table, found.table.assign(city=city), found.tracks.assign(city=city),
            status.assign(city=city), warnings)  # fmt: skip


def build_app_data(
    history: pd.DataFrame,
    names: pd.DataFrame,
    prior: pd.DataFrame | None,
    cutoff: pd.Timestamp | None,
    source_etag: str = "",
    settings: dict | None = None,
    workers: int = 4,
) -> dict:
    """Run the detector on the stored readings and return every table plus the status.

    `history` holds the last 210 days of all stations, `names` the station names and cities, and
    `prior` the tracks of the run before. Alerts that opened before `cutoff` are carried on.
    """
    settings = settings or load_settings()
    index = pd.date_range(history["ts"].min(), history["ts"].max(), freq="h", name="ts")
    city_of = names.set_index("station_id")["city"]
    jobs = []
    for city, part in history.groupby(history["station_id"].map(city_of)):
        mine = None if prior is None else prior[prior["city"] == city]
        jobs.append((city, part, mine, cutoff, index, settings))
    jobs.sort(key=lambda j: -len(j[1]))
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            done = list(pool.map(_one_city, jobs))
    else:
        done = [_one_city(j) for j in jobs]
    recent, alerts, tracks, states = (
        pd.concat([d[i] for d in done], ignore_index=True) for i in range(4)
    )
    places = load_stations()
    stations = names.merge(places, on="station_id", how="left").sort_values("station_id")
    wide = states.pivot(index="station_id", columns="pollutant", values=["status", "code"])
    wide.columns = [f"{a}_{b}" for a, b in wide.columns]
    stations = stations.merge(wide.reset_index(), on="station_id", how="left")
    seen = history.dropna(subset=["pm25", "pm10"], how="all")["station_id"].unique()
    silent = ~stations["station_id"].isin(seen)
    for p in ("pm25", "pm10"):  # some stations measure only one of the two
        state, code = f"status_{p}", f"code_{p}"
        stations = stations.reindex(columns=[*stations, *({state, code} - {*stations})])
        stations[state] = stations[state].astype(object).fillna("NOT ENOUGH DATA")
        stations[code] = stations[code].astype(object).fillna("")
        stations.loc[silent, [state, code]] = "OFFLINE"
    status = {
        "made_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "data_up_to": index[-1].isoformat(),
        "history_from": index[0].isoformat(),
        "source_etag": source_etag,
        "stations": len(stations),
        "reporting": int(history[history["ts"] > index[-1] - pd.Timedelta(days=1)]
                         .dropna(subset=["pm25", "pm10"], how="all")["station_id"].nunique()),
        "counts": {p: stations[f"status_{p}"].value_counts().to_dict() for p in ("pm25", "pm10")},
        "warnings": {job[0]: d[4] for job, d in zip(jobs, done, strict=True) if d[4]},
    }  # fmt: skip
    keys = ["station_id", "ts"]
    return {
        "stations": stations.reset_index(drop=True),
        "recent": recent[COLUMNS["recent"]].sort_values(keys, ignore_index=True),
        "alerts": alerts[COLUMNS["alerts"]].sort_values(
            ["start", "station_id", "pollutant", "code"], ignore_index=True
        ),
        "history": history[COLUMNS["history"]].sort_values(keys, ignore_index=True),
        "tracks": tracks[COLUMNS["tracks"]].sort_values(
            ["station_id", "pollutant", "kind", "opened"], ignore_index=True
        ),
        "status": status,
    }


# ---------------------------------------------------------------- save, check and load


def save(data: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        table = data[name]
        text = [c for c in ("station_id", "city", "pollutant") if c in table]
        table.astype(dict.fromkeys(text, "category")).to_parquet(
            folder / f"{name}.parquet", index=False, compression="zstd"
        )
    text = json.dumps(data["status"], indent=2, ensure_ascii=False) + "\n"
    (folder / "status.json").write_text(text, encoding="utf-8", newline="\n")


def _read(source, name: str) -> pd.DataFrame:
    table = pd.read_parquet(source)
    if lost := [c for c in COLUMNS[name] if c not in table]:
        raise BadData(f"{name} has lost these columns: {', '.join(lost)}")
    text = [c for c in ("station_id", "city", "pollutant") if c in table]
    return table.astype(dict.fromkeys(text, "str"))


def load_folder(folder: Path, tables=TABLES) -> dict:
    out = {name: _read(folder / f"{name}.parquet", name) for name in tables}
    return out | {"status": json.loads((folder / "status.json").read_text(encoding="utf-8"))}


def validate(new: Path, old: Path | None) -> None:
    """Raise BadData unless the files in `new` are fit to replace those in `old`."""
    limit = load_settings()["app"]["max_total_mb"]
    size = sum(f.stat().st_size for f in new.iterdir()) / 1e6
    if size > limit:
        raise BadData(f"The files take {size:.0f} MB, more than the {limit} MB allowed.")
    a = load_folder(new)
    if short := [n for n in ("stations", "recent", "history") if a[n].empty]:
        raise BadData(f"These files are empty: {', '.join(short)}")
    if a["history"].duplicated(["station_id", "ts"]).any():
        raise BadData("Some hours appear twice.")
    last = pd.Timestamp(a["status"]["data_up_to"])
    if last > pd.Timestamp.now(tz=last.tz) + pd.Timedelta(hours=1):
        raise BadData(f"The newest reading is in the future: {last}")
    if old is None:
        return
    b = json.loads((old / "status.json").read_text(encoding="utf-8"))
    if last < pd.Timestamp(b["data_up_to"]):
        raise BadData(f"The new data ends at {last}, before the old data ({b['data_up_to']}).")
    if a["status"]["reporting"] < 0.7 * b["reporting"]:
        raise BadData(
            f"Only {a['status']['reporting']} stations report, down from {b['reporting']}."
        )


def fetch(url: str, timeout: int = 20) -> bytes:
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    return r.content


def _base() -> str:
    """Where to read from. Set AQWATCH_DATA to a folder to look at files built on this machine."""
    return os.environ.get("AQWATCH_DATA", "") or load_settings()["sources"]["app_data_url"]


def _table(base: str, name: str) -> pd.DataFrame:
    if base.startswith("http"):
        return _read(BytesIO(fetch(f"{base}/{name}.parquet")), name)
    return _read(Path(base) / f"{name}.parquet", name)


def load_published() -> AppData:
    """The latest published files. Raises an error when they cannot be read."""
    base = _base()
    if base.startswith("http"):
        status = json.loads(fetch(f"{base}/status.json"))
    else:
        status = json.loads((Path(base) / "status.json").read_text(encoding="utf-8"))
    return AppData(*(_table(base, n) for n in APP_TABLES), status)


def load_sample(problem: str) -> AppData:
    """The few cities bundled with the code, for when the published files cannot be read."""
    d = load_folder(SAMPLE, APP_TABLES)
    return AppData(*(d[n] for n in APP_TABLES), d["status"], problem)


def load_history(sample: bool) -> pd.DataFrame:
    """The last 210 days of readings, needed only to try the detector."""
    return _table(str(SAMPLE) if sample else _base(), "history")

