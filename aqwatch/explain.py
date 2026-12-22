"""Say in plain English why a station was flagged."""

import pandas as pd

CODES = {
    "OFFLINE": "Offline",
    "STUCK": "Stuck on one value",
    "IMPOSSIBLE": "Impossible reading",
    "SPIKE": "Sudden spike",
    "LOW": "Reads too low",
    "HIGH": "Reads too high",
}


def _day(value, other=None) -> str:
    if value is None or pd.isna(value):
        return ""
    t = pd.Timestamp(value)
    year = other is not None and not pd.isna(other) and pd.Timestamp(other).year != t.year
    return f"{t.day} {t:%b}" + (f" {t.year}" if year else "")


def _known(*values) -> bool:
    return all(v is not None and not pd.isna(v) for v in values)


def _hours(a: dict) -> str:
    if not _known(a["start"], a["end"]):
        return ""
    n = round((pd.Timestamp(a["end"]) - pd.Timestamp(a["start"])).total_seconds() / 3600) + 1
    if n >= 72:
        return f"{n / 24:.0f} days"
    return "1 hour" if n == 1 else f"{n} hours"


def _gap(a: dict) -> str:
    if _known(a["actual"], a["expected"]):
        text = (
            f"Read about {a['actual']:.0f} µg/m³ while its neighbours suggest about "
            f"{a['expected']:.0f}."
        )
    else:
        side = "below" if a["code"] == "LOW" else "above"
        text = f"Moved well {side} what its neighbours suggest."
    began, ended = _day(a["start"], a["end"]), _day(a["end"])
    if not began:
        return text + " This gap is unusual for this station."
    if a["open"]:
        return text + f" This gap started on {began} and is unusual for this station."
    when = f"This gap started on {began}, was unusual for this station and ended on {ended}."
    return f"{text} {when}"


def _offline(a: dict) -> str:
    began, hours = _day(a["start"], a["end"]), _hours(a)
    if not began:
        return "Sent no valid reading for 12 hours or more."
    return f"Sent no valid reading for {hours}, starting on {began}."


def _stuck(a: dict) -> str:
    value = f" ({a['actual']:.0f} µg/m³)" if _known(a["actual"]) else ""
    began, hours = _day(a["start"], a["end"]), _hours(a)
    when = f" for {hours}, starting on {began}" if began else " for 6 hours or more"
    return f"Repeated one value{value}{when}. Real air is never that steady."


def _impossible(a: dict) -> str:
    began = _day(a["start"], a["end"])
    when = f" This started on {began}." if began else ""
    if _known(a["evidence"]) and "PM10" in a["evidence"]:
        return (
            "Reported more PM2.5 than PM10 for 3 hours or more. "
            f"PM2.5 is part of PM10, so that cannot happen.{when}"
        )
    return f"Sent values outside the possible range for 3 hours or more.{when}"


def _spike(a: dict) -> str:
    on = f" on {_day(a['start'], a['end'])}" if _day(a["start"], a["end"]) else ""
    if _known(a["actual"], a["expected"]):
        return (
            f"Read {a['actual']:.0f} µg/m³ for an hour or two{on}, when about {a['expected']:.0f} "
            "was expected. No other station nearby shows it."
        )
    return f"Changed sharply for an hour or two{on}. No other station nearby shows it."


def explain(alert) -> str:
    """One or two sentences for one alert (a dictionary or a table row)."""
    a = dict(alert)
    return {
        "OFFLINE": _offline,
        "STUCK": _stuck,
        "IMPOSSIBLE": _impossible,
        "SPIKE": _spike,
        "LOW": _gap,
        "HIGH": lambda x: _gap(x) + " This could also be real pollution nearby.",
    }[a["code"]](a)
