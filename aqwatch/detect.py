"""Turn gaps and rule checks into alerts with a start, an end and a status."""

import copy
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from aqwatch.gaps import compute_gaps, normal_gap, recent_gap, usual_change
from aqwatch.rules import check_impossible, check_offline, check_spike, check_stuck

POLLUTANTS = ("pm25", "pm10")
WINDOW = 72
HOUR = pd.Timedelta(hours=1)
OK, FAULTY, CHECK = "OK", "PROBABLY FAULTY", "NEEDS CHECKING"
OFFLINE, UNKNOWN = "OFFLINE", "NOT ENOUGH DATA"
ALERT_COLUMNS = [
    "station_id", "pollutant", "code", "status", "start", "end", "open", "severity",
    "expected", "actual", "evidence",
]  # fmt: skip
TRACK_COLUMNS = [
    "station_id", "pollutant", "kind", "code", "opened", "start", "end", "open",
    "normal", "scale", "peak", "latest", "expected", "actual",
]  # fmt: skip


@dataclass(frozen=True)
class Alerts:
    table: pd.DataFrame  # one row per alert, for people
    tracks: pd.DataFrame  # the frozen normal gaps behind them, needed to continue later
    expected: dict = field(default_factory=dict)  # hour by station, for each pollutant


def accept_new_normal(settings: dict, station_id: str, date: str) -> dict:
    """Settings in which a confirmed, permanent change at a station is accepted from `date`.

    To make it last, add the same entry under [[accepted_changes]] in config/settings.toml.
    """
    out = copy.deepcopy(settings)
    out.setdefault("accepted_changes", []).append({"station_id": station_id, "date": date})
    return out


def _onset(change: np.ndarray, opened: int) -> int:
    """Best guess of when a change began, looking back from the hour the alert opened.

    `change` is the gap minus the normal gap, signed so that the fault is positive. The start is
    where the running total of (change - half its present size) is lowest.
    """
    a = max(0, opened - 2 * WINDOW)
    x = change[a : opened + 1]
    x = np.where(np.isnan(x), 0.0, x - np.nanmedian(x[-WINDOW:]) / 2)
    return min(opened, a + int(np.argmin(np.concatenate([[0.0], np.cumsum(x)]))))


def _follow(level, moving, normal, scale, sign, check, strong, first, stop, close_hours):
    """Follow an alert from row `first` until it closes.

    `moving` is the ordinary score, whose normal gap keeps adapting. The frozen score compares with
    the normal gap from before the alert. Weak evidence should not freeze a station's normal, so
    the frozen score decides only once it has passed the `strong` limit.
    Returns the last abnormal row, the row where scanning may resume (None if still open), the
    highest score, the latest score, and whether the normal gap was frozen.
    """
    frozen = sign * (level[first:stop] - normal) / scale
    hours = np.arange(len(frozen))
    is_strong = np.maximum.accumulate(np.where(np.isnan(frozen), -np.inf, frozen)) > strong
    z = np.where(is_strong, frozen, sign * moving[first:stop])
    bad = z > check
    bad[0] = True
    last_bad = np.maximum.accumulate(np.where(bad, hours, 0))
    good = np.cumsum(z <= check)
    closed = np.flatnonzero(good - good[last_bad] >= close_hours)
    until = int(closed[0]) if len(closed) else len(z)
    last = int(last_bad[until - 1])
    peak = float(np.nanmax(np.append(z[: last + 1], check)))
    resume = first + until if len(closed) else None
    known = z[: last + 1][~np.isnan(z[: last + 1])]
    latest = float(known[-1]) if len(known) else check
    return first + last, resume, peak, latest, bool(is_strong[last])


class _Station:
    """Finds LOW and HIGH alerts for one station and pollutant."""

    def __init__(self, gap: pd.Series, limits: dict, settings: dict, reset: int | None):
        self.index, self.limits, self.settings = gap.index, limits, settings
        self.reset, self.gap = reset, gap.to_numpy(dtype=float)
        self.close = settings["alerts"]["close_hours"]

    def _frame(self, values):
        return pd.DataFrame({"x": values})

    def short(self, H, B, scale, seeds, cutoff):
        """Compare the last 72 hours with the 30 days before them."""
        n, tracks = len(H), []
        B, scale, clean = B.copy(), scale.copy(), self.gap.copy()
        self.normal = B  # the normal gap as finally used, kept for the expected readings
        change = H - B
        seeds = list(seeds)
        at = 0
        while True:
            found = None
            if seeds:
                s = seeds.pop(0)
                found = (s["row"], s["sign"], s["normal"], s["scale"], s["start_row"], s["peak"])
            else:
                i = self._next(change, scale, max(at, cutoff), "low_check", "high_check")
                if i is None:
                    return tracks
                sign = 1 if change[i] > 0 else -1
                start = _onset(sign * (self.gap - B[i]), i)
                found = (i, sign, B[i], scale[i], max(start, at), 0.0)
            i, sign, normal, spread, start, peak = found
            check, strong = (
                self.limits[k]
                for k in (
                    ("low_check", "low_faulty") if sign < 0 else ("high_check", "high_strong")
                )
            )
            stop = self._stop(i)
            last, resume, high, latest, froze = _follow(
                H, change / scale, normal, spread, sign, check, strong, max(i, 0), stop, self.close
            )
            if resume is None and stop < n:
                resume = stop
            tracks.append(
                self._track(
                    "short", sign, i, start, last, resume, normal, spread, max(peak, high), latest
                )
            )
            if froze or peak > strong:
                B[max(start, 0) : last + 1] = normal
            self.normal = B
            if resume is None:
                return tracks
            at = resume
            if froze or peak > strong:
                self._forget(clean, H, B, scale, change, max(start, 0), last, normal, spread)

    def _forget(self, clean, H, B, scale, change, start, last, normal, spread):
        """Take the faulty hours out of the station's idea of normal, in place."""
        m = self.settings["method"]
        clean[start : last + 1] = np.nan
        change[start : last + 1] = np.nan
        a, b = last + 1, min(len(H), last + 1 + m["baseline_hours"] + WINDOW)
        if self.reset is not None and a <= self.reset:
            b = min(b, self.reset)
        lead = max(0, a - m["baseline_hours"] - WINDOW)
        if self.reset is not None and a > self.reset:
            lead = max(lead, self.reset)
        fresh = normal_gap(self._frame(clean[lead:b]), WINDOW)["x"].to_numpy()[a - lead :]
        B[a:b] = np.where(np.isnan(fresh), normal, fresh)
        change[a:b] = H[a:b] - B[a:b]
        c = min(len(H), b + m["scale_hours"] + WINDOW)
        lead = max(0, a - m["scale_hours"] - WINDOW)
        fresh = usual_change(self._frame(change[lead:c]), WINDOW)["x"].to_numpy()[a - lead :]
        scale[a:c] = np.where(np.isnan(fresh), spread, fresh)

    def long(self, M, L, scale, seeds, cutoff):
        """Compare the last 30 days with the 180 days before them, for slow or lasting changes."""
        tracks, at, seeds = [], 0, list(seeds)
        change = M - L
        while True:
            if seeds:
                s = seeds.pop(0)
                i, sign, normal, spread, start, peak = (
                    s["row"], s["sign"], s["normal"], s["scale"], s["start_row"], s["peak"],
                )  # fmt: skip
            else:
                i = self._next(change, scale, max(at, cutoff), "long_low", "long_high")
                if i is None:
                    return tracks
                sign = 1 if change[i] > 0 else -1
                normal, spread, start, peak = L[i], scale[i], i, 0.0
            limit = self.limits["long_low" if sign < 0 else "long_high"]
            stop = self._stop(i)
            last, resume, high, latest, _ = _follow(
                M, change / scale, normal, spread, sign, limit, limit, max(i, 0), stop, self.close
            )
            if resume is None and stop < len(M):
                resume = stop
            tracks.append(
                self._track(
                    "long", sign, i, start, last, resume, normal, spread, max(peak, high), latest
                )
            )
            if resume is None:
                return tracks
            at = resume

    def _stop(self, i):
        """An accepted change ends every alert that is open on that date."""
        return self.reset if self.reset is not None and i < self.reset else len(self.gap)

    def _next(self, change, scale, at, low, high):
        z = change[at:] / scale[at:]
        hit = np.flatnonzero((z < -self.limits[low]) | (z > self.limits[high]))
        return at + int(hit[0]) if len(hit) else None

    def _track(self, kind, sign, i, start, last, resume, normal, spread, peak, latest):
        t0 = self.index[0]
        return {
            "kind": kind,
            "code": "LOW" if sign < 0 else "HIGH",
            "opened": t0 + i * HOUR,
            "start": t0 + start * HOUR,
            "end": self.index[last],
            "open": resume is None,
            "normal": float(normal),
            "scale": float(spread),
            "peak": float(peak),
            "latest": float(latest),
        }


def _seeds(prior: pd.DataFrame | None, station, pollutant, kind, index, cutoff) -> list[dict]:
    """Earlier alerts to carry on with. Rows may be negative when they began before our data."""
    if prior is None or prior.empty:
        return []
    p = prior[
        (prior.station_id == station)
        & (prior.pollutant == pollutant)
        & (prior.kind == kind)
        & (prior.opened < cutoff)
        & (prior.end >= index[0])
    ].sort_values("opened")
    return [
        {
            "row": int((r.opened - index[0]) / HOUR),
            "start_row": int((r.start - index[0]) / HOUR),
            "sign": -1 if r.code == "LOW" else 1,
            "normal": r.normal,
            "scale": r.scale,
            "peak": r.peak if r.opened < index[0] else 0.0,
        }
        for r in p.itertuples()
    ]


def _resets(settings: dict, index: pd.DatetimeIndex) -> dict[str, int]:
    """Row of the latest accepted change for each station."""
    rows = {}
    for change in settings.get("accepted_changes", []):
        day = pd.Timestamp(change["date"], tz=index.tz)
        row = int(index.searchsorted(day))
        if 0 < row < len(index):
            rows[change["station_id"]] = max(row, rows.get(change["station_id"], 0))
    return rows


def base_tables(gap: pd.DataFrame, settings: dict) -> dict[str, pd.DataFrame]:
    """Everything the two comparisons need, before any freezing."""
    m = settings["method"]

    def tables(g):
        return {
            "H": recent_gap(g, WINDOW),
            "B": normal_gap(g, WINDOW),
            "M": g.rolling(m["baseline_hours"], min_periods=m["baseline_min_hours"]).median(),
            "L": g.rolling(m["long_baseline_hours"], min_periods=m["long_min_hours"])
            .median()
            .shift(m["baseline_hours"]),
        }

    out = tables(gap)
    for station, row in _resets(settings, gap.index).items():
        if station in gap:  # after an accepted change, learn only from what came later
            for name, fresh in tables(gap[[station]].iloc[row:]).items():
                out[name].loc[gap.index[row] :, station] = fresh[station]
    out["scale"] = usual_change(out["H"] - out["B"], WINDOW)
    return out


def _gap_tracks(wide, gaps, pollutant, settings, prior, cutoff):
    """The LOW and HIGH tracks of every station in `gaps`, and the readings it should have shown."""
    t = base_tables(gaps["gap"], settings)
    index = wide.index
    resets = _resets(settings, index)
    row = int(index.searchsorted(cutoff)) if cutoff is not None else 0
    tracks, expected = [], {}
    for s in gaps["gap"].columns:
        one = _Station(gaps["gap"][s], settings["thresholds"][pollutant], settings, resets.get(s))
        column = {k: v[s].to_numpy(dtype=float) for k, v in t.items()}
        for kind, a, b in (("short", "H", "B"), ("long", "M", "L")):
            seeds = _seeds(prior, s, pollutant, kind, index, cutoff)
            for track in getattr(one, kind)(column[a], column[b], column["scale"], seeds, row):
                last = index.get_loc(track["end"])
                if not track["open"]:  # a finished alert is described by its worst three days
                    first = max(0, index.searchsorted(track["opened"]))
                    change = np.abs(column[a][first : last + 1] - track["normal"])
                    if not np.isnan(change).all():
                        last = first + int(np.nanargmax(change))
                part = slice(max(0, last - WINDOW + 1), last + 1)
                usual = np.expm1(gaps["neighbours"][s].iloc[part] + track["normal"])
                seen = wide[s].iloc[part].where(usual.notna())
                track |= {"station_id": s, "pollutant": pollutant}
                track |= {"expected": usual.where(seen.notna()).median(), "actual": seen.median()}
                tracks.append(track)
        expected[s] = np.expm1(gaps["neighbours"][s] + one.normal)
    return pd.DataFrame(tracks, columns=TRACK_COLUMNS), pd.DataFrame(expected, index=index)


def _alerts_from_tracks(tracks: pd.DataFrame, settings: dict) -> pd.DataFrame:
    t = tracks.copy()
    limits = settings["thresholds"]
    names = {("short", "LOW"): "low_check", ("short", "HIGH"): "high_check",
             ("long", "LOW"): "long_low", ("long", "HIGH"): "long_high"}  # fmt: skip
    limit = [limits[r.pollutant][names[r.kind, r.code]] for r in t.itertuples()]
    faulty = [  # an open alert shows its present level, a closed one the worst it reached
        r.kind == "short"
        and r.code == "LOW"
        and (r.latest if r.open else r.peak) > limits[r.pollutant]["low_faulty"]
        for r in t.itertuples()
    ]
    t["severity"] = t["peak"] / np.array(limit, dtype=float)
    t["status"] = np.where(np.array(faulty, dtype=bool), FAULTY, CHECK)
    t["evidence"] = np.where(
        t["kind"] == "long", "30-day gap against the 180 days before", "72-hour gap against 30 days"
    )
    return t[ALERT_COLUMNS]


def _rule_alerts(
    readings: dict, pollutant: str, neighbours: pd.DataFrame, expected: pd.DataFrame, settings: dict
) -> list[pd.DataFrame]:
    wide, rules = readings[pollutant], settings["rules"]
    # In heavy smoke a whole city can pass the instruments' limit, so that alone is not a fault.
    extreme = settings["data"]["invalid_high"] * rules["smoke_share"]
    bad = readings[f"{pollutant}_bad"].reindex(columns=wide.columns, fill_value=False)
    bad = bad & ~(np.expm1(neighbours) >= extreme)
    parts = [
        (check_offline(wide), OFFLINE, rules["offline_hours"]),
        (check_stuck(wide), FAULTY, rules["stuck_hours"]),
        (
            check_impossible(readings["pm25"], readings["pm10"], bad),
            FAULTY,
            rules["impossible_hours"],
        ),
        (check_spike(wide, expected), CHECK, 1),
    ]
    out = []
    for table, status, limit in parts:
        hours = (table["end"] - table["start"]) / HOUR + 1
        table = table.assign(status=status, pollutant=pollutant, severity=hours / limit)
        table["actual"], table["expected"] = np.nan, np.nan
        for r in table[table.code.isin(["STUCK", "SPIKE"])].itertuples():
            span = slice(r.start, r.end)
            table.loc[r.Index, "actual"] = wide[r.station_id].loc[span].mean()
            table.loc[r.Index, "expected"] = expected[r.station_id].loc[span].mean()
        near = wide.index[-1] - settings["alerts"]["close_hours"] * HOUR
        table["open"] = table["end"] > near if status != OFFLINE else table["end"] == wide.index[-1]
        out.append(table[ALERT_COLUMNS])
    return out


def _join(table: pd.DataFrame, hours: int) -> pd.DataFrame:
    """Join alerts of the same type at the same station that overlap or nearly touch."""
    keys = ["station_id", "pollutant", "code"]
    rows = []
    for r in table.sort_values([*keys, "start", "end"]).to_dict("records"):
        last = rows[-1] if rows else None
        if (
            last
            and all(last[k] == r[k] for k in keys)
            and (r["start"] - last["end"]) / HOUR - 1 < hours
        ):
            if r["open"] or (r["severity"] >= last["severity"] and not last["open"]):
                last |= {k: r[k] for k in ("expected", "actual", "evidence")}
            last["end"] = max(last["end"], r["end"])
            last["open"] |= r["open"]
            last["severity"] = max(last["severity"], r["severity"])
            last["status"] = FAULTY if FAULTY in (last["status"], r["status"]) else last["status"]
        else:
            rows.append(dict(r))
    out = pd.DataFrame(rows, columns=ALERT_COLUMNS)
    return out.sort_values(["start", *keys], ignore_index=True)


def detect(
    readings: dict[str, pd.DataFrame],
    weights: pd.DataFrame,
    settings: dict,
    prior: pd.DataFrame | None = None,
    cutoff: pd.Timestamp | None = None,
    only: list[str] | None = None,
) -> Alerts:
    """Find every alert in one city.

    `readings` holds hour by station tables: pm25, pm10, pm25_bad and pm10_bad.
    To continue from an earlier run, pass its `tracks` as `prior` and the first new hour as
    `cutoff`: earlier alerts keep their frozen normal gap and no new ones open before the cutoff.
    `only` limits the answer to some stations.
    """
    tables, tracks, shown = [], [], {}
    for p in POLLUTANTS:
        wide = readings[p]
        if wide.shape[1] == 0:
            continue
        gaps = compute_gaps(wide, weights, only)
        t, shown[p] = _gap_tracks(wide, gaps, p, settings, prior, cutoff)
        expected = np.expm1(gaps["neighbours"] + normal_gap(gaps["gap"], WINDOW))
        tracks.append(t)
        tables.append(_alerts_from_tracks(t, settings))
        asked = readings
        if only:
            asked = {k: v.loc[:, v.columns.isin(only)] for k, v in readings.items()}
        tables += _rule_alerts(asked, p, gaps["neighbours"], expected, settings)
    tables = [t for t in tables if len(t)]
    tracks = [t for t in tracks if len(t)]
    table = pd.concat(tables, ignore_index=True) if tables else pd.DataFrame(columns=ALERT_COLUMNS)
    return Alerts(
        _join(table, settings["alerts"]["join_hours"]),
        pd.concat(tracks, ignore_index=True) if tracks else pd.DataFrame(columns=TRACK_COLUMNS),
        shown,
    )


def current_status(
    readings: dict[str, pd.DataFrame], weights: pd.DataFrame, alerts: Alerts, settings: dict
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Status of every station in the last hour, and a warning for each pollutant if needed."""
    rows, warnings = [], {}
    share = settings["alerts"]["city_warning_share"]
    for p in POLLUTANTS:
        wide = readings[p]
        if wide.shape[1] == 0:
            continue
        gap = compute_gaps(wide, weights)["gap"]
        t = base_tables(gap, settings)
        known = (t["H"].notna() & t["B"].notna() & t["scale"].notna()).iloc[-1]
        now = alerts.table[alerts.table.open & (alerts.table.pollutant == p)]
        states = {}
        for s in wide.columns:
            mine = now[now.station_id == s]
            codes = set(mine.code)
            if "OFFLINE" in codes:
                states[s] = (OFFLINE, "OFFLINE")
            elif (mine.status == FAULTY).any():
                states[s] = (FAULTY, mine[mine.status == FAULTY].code.iloc[0])
            elif len(mine):
                states[s] = (CHECK, mine.sort_values("severity").code.iloc[-1])
            else:
                states[s] = (OK, "") if known[s] else (UNKNOWN, "")
        reporting = [s for s in states if states[s][0] != OFFLINE]
        off = [s for s in reporting if states[s][1] in ("LOW", "HIGH")]
        if len(states) - len(reporting) > share * len(states):
            warnings[p] = "Most stations in this city are offline."
        elif len(off) > share * len(reporting):
            warnings[p] = "Most stations in this city disagree with each other."
        if p in warnings:
            for s in off:
                states[s] = (UNKNOWN, "")
        rows += [(s, p, state, code) for s, (state, code) in states.items()]
    return pd.DataFrame(rows, columns=["station_id", "pollutant", "status", "code"]), warnings
