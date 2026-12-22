"""What flagged stations do to a city's average."""

import pandas as pd


def flagged_hours(wide: pd.DataFrame, alerts: pd.DataFrame) -> pd.DataFrame:
    """True where a station is inside one of the given alerts."""
    out = pd.DataFrame(False, index=wide.index, columns=wide.columns)
    for a in alerts.itertuples():
        if a.station_id in out:
            out.loc[a.start : a.end, a.station_id] = True
    return out


def city_average_effect(wide: pd.DataFrame, alerts: pd.DataFrame) -> pd.DataFrame:
    """Daily city average with every station, and without the stations flagged that day."""
    day = wide.resample("D").mean().where(wide.resample("D").count() >= 12)
    off = flagged_hours(wide, alerts).resample("D").mean() >= 0.5
    kept = day.where(~off)
    return pd.DataFrame({
        "all": day.mean(axis=1), "kept": kept.mean(axis=1),
        "stations": day.notna().sum(axis=1), "flagged": (off & day.notna()).sum(axis=1),
    })  # fmt: skip
