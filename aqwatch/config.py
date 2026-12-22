"""Load settings from config/settings.toml and define the project's folders."""

import tomllib
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_FILE = ROOT / "config" / "settings.toml"
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
REFERENCE = ROOT / "data" / "reference"
LIVE = ROOT / "data" / "live"
SAMPLE = ROOT / "data" / "sample"
REPORTS = ROOT / "reports"

HISTORY_FILE = RAW / "cpcb-hourly-air-quality.parquet"
RECENT_FILE = RAW / "latest-air-quality.parquet"
STATIONS_FILE = REFERENCE / "stations.csv"


@lru_cache(maxsize=4)
def load_settings(path: Path = SETTINGS_FILE) -> dict:
    """Return all settings as nested dictionaries. Treat the result as read-only."""
    with open(path, "rb") as f:
        return tomllib.load(f)
