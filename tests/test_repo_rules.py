"""Checks on wording across the whole repository."""

import re
import subprocess

import pandas as pd
import pytest

from aqwatch.config import ROOT, STATIONS_FILE

WORD_LIST = ROOT / ".local" / "forbidden.txt"
TEXT = {".py", ".md", ".toml", ".txt", ".yml", ".cff", ".json", ".csv", ".example", ""}


def tracked_files():
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [ROOT / line for line in out.splitlines() if (ROOT / line).suffix in TEXT]


def station_names():
    """Official station names are place names, so words inside them do not count."""
    names = pd.read_csv(STATIONS_FILE, comment="#")["station_name"].dropna().str.strip()
    places = names.str.split(",").str[0]
    return sorted({*names, *places}, key=len, reverse=True)


def test_no_forbidden_words_in_tracked_files():
    if not WORD_LIST.exists():
        pytest.skip("no local word list on this machine")
    words = [w.strip() for w in WORD_LIST.read_text(encoding="utf-8").splitlines() if w.strip()]
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, words)) + r")\b", re.IGNORECASE)
    names = re.compile("|".join(map(re.escape, station_names())))
    found = []
    for path in tracked_files():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if match := pattern.search(names.sub("", line)):
                found.append(f"{path.relative_to(ROOT)}:{n}: {match.group()}")
    assert not found, "\n".join(found)
