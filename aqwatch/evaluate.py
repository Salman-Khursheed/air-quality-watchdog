"""Measure how well each method finds artificial faults added to real readings.

A sample is one station at one moment. Each sample is scored as it was, and again after a fault is
added to its last hours. A good method gives the damaged version a clearly higher score.
"""

import json
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from zlib import crc32

import numpy as np
import pandas as pd

from aqwatch.config import PROCESSED, REPORTS, SETTINGS_FILE, load_settings
from aqwatch.faults import FAULTS, GAP_FAULTS, RULE_FAULTS, damage
from aqwatch.gaps import compute_gaps, window_features
from aqwatch.pipeline import city_wide, load_city, write_json
from aqwatch.rules import check_offline, check_spike, check_stuck
from aqwatch.stations import equal_weights, load_stations, neighbour_weights

WINDOWS = (24, 72, 168)
MAIN = 72
LENGTH = 720 + 168  # hours of history needed to score one moment
PATH = LENGTH + 336  # and to score every hour of the longest fault
RESAMPLES = 400
METHODS = {
    "own_usual": "1. Station's own usual level for that hour and month",
    "fixed_gap": "2. Fixed gap from the city median",
    "adaptive": "3. Adaptive gap",
    "scaled": "4. Adaptive gap, scaled",
    "scaled_distance": "5. Adaptive gap, scaled, distance weights",
    "boosted": "6. Gradient-boosted classifier on all windows",
}
TRAINING_LENGTHS = (12, 18, 24, 36, 48, 72, 96, 120, 168, 240, 336, 480)
CHECK_LENGTHS = (24, 72, 168, 336)
# The method the detector uses. See choose_simplest and section 8 of context.md.
DETECTOR = "scaled"
SPACING_DAYS = {"build": 14, "validation": 2, "test": 3}


@dataclass
class Samples:
    """Arrays with one row per sample. Hours run left to right and end at the sampled moment."""

    station: np.ndarray
    city: np.ndarray
    reading: np.ndarray  # µg/m³
    equal: np.ndarray  # what the neighbours suggest, equal weights, log scale
    distance: np.ndarray  # the same with distance weights
    usual: np.ndarray  # the station's own usual level for that hour and month, log scale
    scale_equal: np.ndarray  # one column per window
    scale_distance: np.ndarray
    z_long: np.ndarray  # 30-day gap against the 180 days before, scaled

    def pick(self, rows) -> "Samples":
        return Samples(**{f.name: getattr(self, f.name)[rows] for f in fields(self)})

    def __len__(self):
        return len(self.station)


def usual_level(y: pd.DataFrame, split: list[str]) -> pd.DataFrame:
    """Median log reading for each month and hour of day, learned in the build period only."""
    first, last = (y.index.searchsorted(pd.Timestamp(t, tz=y.index.tz)) for t in split)
    past = y.iloc[first:last]
    table = past.groupby([past.index.month, past.index.hour]).median()
    keys = pd.MultiIndex.from_arrays([y.index.month, y.index.hour])
    return pd.DataFrame(table.reindex(keys).to_numpy(), index=y.index, columns=y.columns)


def make_city_samples(city: str, pollutant: str) -> None:
    """Cut one city into samples for every split and save them."""
    s = load_settings()
    wide = city_wide(load_city(city), pollutant)
    places = pd.DataFrame({"station_id": wide.columns}).merge(load_stations(), how="left")
    y = np.log1p(wide)
    blocks = {}
    weights = {"equal": equal_weights(wide.columns), "distance": neighbour_weights(places)}
    for name, w in weights.items():
        gaps = compute_gaps(wide, w)
        blocks[name] = gaps["neighbours"].to_numpy(np.float32)
        feats = [window_features(gaps["gap"], k) for k in WINDOWS]
        blocks[f"scale_{name}"] = np.stack([f.scale.to_numpy(np.float32) for f in feats], axis=2)
        blocks[f"ready_{name}"] = np.all([f.z.notna().to_numpy() for f in feats], axis=0)
    m = s["method"]
    gap = gaps["gap"]
    month = gap.rolling(m["baseline_hours"], min_periods=m["baseline_min_hours"]).median()
    before = gap.rolling(m["long_baseline_hours"], min_periods=m["long_min_hours"]).median()
    z_long = ((month - before.shift(m["baseline_hours"])) / feats[1].scale).to_numpy(np.float32)
    usual = usual_level(y, s["splits"]["build"]).to_numpy(np.float32)
    reading = wide.to_numpy(np.float32)
    ready = blocks["ready_equal"] & blocks["ready_distance"] & ~np.isnan(usual)
    # the build period has to keep 14 days clear before its first sample
    for split, days in SPACING_DAYS.items():
        start, end = (pd.Timestamp(t, tz=wide.index.tz) for t in s["splits"][split])
        a, b = wide.index.searchsorted(start) + 336, wide.index.searchsorted(end)
        rng = np.random.default_rng(crc32(f"{city}{pollutant}{split}".encode()))
        rows, cols = [], []
        for j in range(wide.shape[1]):
            grid = np.arange(a, b, days * 24)
            t = grid + rng.integers(0, days * 24, len(grid))
            t = t[(t < b) & (t >= PATH)]
            t = t[ready[t, j]]
            rows.append(t)
            cols.append(np.full(len(t), j))
        rows, cols = np.concatenate(rows), np.concatenate(cols)
        back = rows[:, None] + np.arange(-PATH + 1, 1)
        at = cols[:, None]
        folder = PROCESSED / "samples" / pollutant / split
        folder.mkdir(parents=True, exist_ok=True)
        np.savez(
            folder / f"{city}.npz",
            station=wide.columns.to_numpy(dtype=str)[cols],
            city=np.full(len(rows), city),
            reading=reading[back, at],
            equal=blocks["equal"][back, at],
            distance=blocks["distance"][back, at],
            usual=usual[back, at],
            scale_equal=blocks["scale_equal"][rows, cols],
            scale_distance=blocks["scale_distance"][rows, cols],
            z_long=z_long[rows, cols],
        )


def load_samples(pollutant: str, split: str, cities: list[str]) -> Samples:
    parts = []
    for city in cities:
        with np.load(PROCESSED / "samples" / pollutant / split / f"{city}.npz") as f:
            parts.append({k: f[k] for k in f.files})
    return Samples(**{k: np.concatenate([p[k] for p in parts]) for k in parts[0]})


# ---------------------------------------------------------------- scoring


def median_ignoring_gaps(x: np.ndarray, min_count: int) -> np.ndarray:
    """Row medians that skip missing values. Much faster than numpy's version for many rows."""
    x = np.sort(x, axis=1)  # missing values sort last
    n = x.shape[1] - np.isnan(x).sum(axis=1)
    rows = np.arange(len(x))
    k = np.maximum(n, 1)
    out = (x[rows, (k - 1) // 2] + x[rows, k // 2]) / 2
    return np.where(n >= min_count, out, np.nan)


def window_scores(gap: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    """The gap now and the normal gap, exactly as aqwatch.gaps works them out."""
    m = load_settings()["method"]
    need = math.ceil(m["window_min_share"] * window)
    before = gap[:, -window - m["baseline_hours"] : -window]
    return (
        median_ignoring_gaps(gap[:, -window:], need),
        median_ignoring_gaps(before, m["baseline_min_hours"]),
    )


def all_scores(s: Samples, reading: np.ndarray, back: int = 0, model=None) -> dict:
    """Signed score of every method for every sample, `back` hours before the sampled moment.

    Negative means too low and positive means too high. The scale is the one at the sampled
    moment, a small simplification: it looks at 120 days, so a few hours do not change it.
    """
    end = reading.shape[1] - back
    span = slice(end - LENGTH, end)
    y = np.log1p(reading[:, span])
    equal, distance = y - s.equal[:, span], y - s.distance[:, span]
    need = math.ceil(load_settings()["method"]["window_min_share"] * MAIN)
    out = {
        "own_usual": median_ignoring_gaps((y - s.usual[:, span])[:, -MAIN:], need),
    }
    features = []
    for i, window in enumerate(WINDOWS):
        H, B = window_scores(equal, window)
        if window == MAIN:
            out["fixed_gap"], out["adaptive"] = H, H - B
        out[f"scaled_{window}"] = (H - B) / s.scale_equal[:, i]
        H, B = window_scores(distance, window)
        out[f"scaled_distance_{window}"] = (H - B) / s.scale_distance[:, i]
        features += [H, B, H - B, s.scale_distance[:, i], (H - B) / s.scale_distance[:, i]]
    out["scaled"], out["scaled_distance"] = out[f"scaled_{MAIN}"], out[f"scaled_distance_{MAIN}"]
    for name in ("scaled", "scaled_distance"):
        three = np.stack([out[f"{name}_{w}"] for w in WINDOWS])
        big = np.nanargmax(np.where(np.isnan(three), -1, np.abs(three)), axis=0)
        out[f"{name}_largest"] = three[big, np.arange(three.shape[1])]
    out["features"] = np.stack(features, axis=1)
    if model is not None:
        chance = np.log(model.predict_proba(out["features"]) + 1e-6)  # order: clean, high, low
        out["boosted_low"] = chance[:, 2] - chance[:, 0]
        out["boosted_high"] = chance[:, 1] - chance[:, 0]
    return out


def side(scores: dict, method: str, sign: int) -> np.ndarray:
    """Score of a method where larger always means more suspicious in the given direction."""
    if method == "boosted":
        return scores["boosted_low" if sign < 0 else "boosted_high"]
    return sign * scores[method]


def direction(fault) -> int:
    return 1 if fault.kind == "high" else -1


def damage_varied(reading: np.ndarray, fault, hours: np.ndarray) -> np.ndarray:
    """Damage each row for its own number of hours."""
    out = reading.copy()
    for h in np.unique(hours):
        rows = hours == h
        out[rows] = damage(reading[rows], fault.kind, fault.size, int(h))
    return out


def fit_boosted(build: Samples, any_length: bool = True):
    """Train the classifier on the build period, with artificial faults of every size.

    Faults get random lengths. With fixed lengths the classifier learns the length used in the
    test instead of the fault, which looks good here and fails on faults of any other length.
    """
    from sklearn.ensemble import HistGradientBoostingClassifier

    rng = np.random.default_rng(0)
    x = [all_scores(build, build.reading)["features"]]
    target = [np.zeros(len(build), int)]
    for fault in GAP_FAULTS:
        hours = np.full(len(build), fault.hours)
        if any_length:
            hours = rng.choice(TRAINING_LENGTHS, len(build))
        x.append(all_scores(build, damage_varied(build.reading, fault, hours))["features"])
        target.append(np.full(len(build), 1 if fault.kind == "high" else 2))
    model = HistGradientBoostingClassifier(
        class_weight="balanced", learning_rate=0.06, max_iter=300, max_leaf_nodes=15,
        min_samples_leaf=100, early_stopping=False, random_state=0,
    )  # fmt: skip
    return model.fit(np.concatenate(x), np.concatenate(target))


# ---------------------------------------------------------------- numbers with ranges


def _resample(station: np.ndarray, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """How often each station is drawn in each resample, and each row's station number."""
    names, number = np.unique(station, return_inverse=True)
    rng = np.random.default_rng(seed)
    counts = rng.multinomial(len(names), np.full(len(names), 1 / len(names)), RESAMPLES)
    return counts.astype(np.float64), number


def _range(value: float, draws: np.ndarray) -> dict:
    low, high = np.nanpercentile(draws, [2.5, 97.5])
    return {"value": round(float(value), 4), "low": round(float(low), 4),
            "high": round(float(high), 4)}  # fmt: skip


def share_with_range(hit: np.ndarray, station: np.ndarray) -> dict:
    """Share of True, with a 95% range from resampling whole stations."""
    counts, number = _resample(station)
    hits, total = np.bincount(number, hit), np.bincount(number)
    return _range(np.mean(hit), (counts @ hits) / (counts @ total))


def auc_with_range(clean: np.ndarray, faulty: np.ndarray, station: np.ndarray) -> dict:
    """Chance that a damaged sample scores above a clean one, with a 95% range by station."""
    counts, number = _resample(station)
    counts = np.vstack([np.ones(counts.shape[1]), counts])
    order = np.argsort(np.concatenate([clean, faulty]), kind="stable")
    is_faulty = order >= len(clean)
    who = np.concatenate([number, number])[order]
    draws = np.empty(len(counts))
    for i, c in enumerate(counts):
        w = c[who]
        below = np.cumsum(np.where(is_faulty, 0, w))
        draws[i] = (w * below)[is_faulty].sum() / (below[-1] * w[is_faulty].sum())
    return _range(draws[0], draws[1:])


def choose_simplest(auc: dict[str, float], order: list[str], margin: float) -> str:
    best = max(auc.values())
    return next(m for m in order if auc[m] >= best - margin)


# ---------------------------------------------------------------- rules


def rule_result(kind, size, hours, reading, expected, station) -> dict:
    """Share of faults a rule catches, and how often it fires on the same hours untouched."""
    ids = [f"s{i}" for i in range(len(reading))]
    index = pd.date_range("2026-01-01", periods=96 + 24, freq="h", name="ts")
    exp = pd.DataFrame(expected[:, -len(index) :].T, index=index, columns=ids)
    began = index[-hours]

    def fired(values):
        wide = pd.DataFrame(values[:, -len(index) :].T, index=index, columns=ids)
        if kind == "stuck":
            found = check_stuck(wide)
        elif kind == "silent":
            found = check_offline(wide)
        else:
            found = check_spike(wide, exp)
        return np.isin(ids, found[found["end"] >= began]["station_id"].to_numpy(dtype=str))

    return {
        "caught": share_with_range(fired(damage(reading, kind, size, hours)), station),
        "false_alarms": share_with_range(fired(reading), station),
    }


# ---------------------------------------------------------------- hours until detection


def detection_delay(s: Samples, fault, limits: dict, model, step: int = 3) -> dict:
    """Hours from the start of a fault to the first score past the limit.

    Samples already past the limit when the fault begins are left out.
    """
    rng = np.random.default_rng(3)
    s = s.pick(np.sort(rng.choice(len(s), min(len(s), 1500), replace=False)))
    bad = damage(s.reading, fault.kind, fault.size, fault.hours)
    sign = direction(fault)
    before = all_scores(s, s.reading, fault.hours, model)
    steps = list(range(step, fault.hours + 1, step))
    first = {key: np.full(len(s), np.nan) for key in limits}
    for h in steps:
        now = all_scores(s, bad, fault.hours - h, model)
        for key, limit in limits.items():
            hit = np.isnan(first[key]) & (side(now, key[0], sign) > limit[sign])
            first[key][hit] = h
    out = {}
    for (method, rate), limit in limits.items():
        fresh = ~(side(before, method, sign) > limit[sign])
        hours = first[method, rate][fresh]
        found = ~np.isnan(hours)
        out.setdefault(method, {})[rate] = {
            "median_hours": float(np.median(hours[found])) if found.any() else None,
            "found_during_fault": round(float(found.mean()), 4),
        }
    return out


# ---------------------------------------------------------------- the two stages


def _limits(clean: dict, rate: float) -> dict[str, dict[int, float]]:
    return {
        m: {sign: float(np.nanquantile(side(clean, m, sign), 1 - rate)) for sign in (-1, 1)}
        for m in METHODS
    }


def compare(s: Samples, model, limits: dict[str, dict], delays: bool) -> dict:
    """Every method on every gap fault, then every rule fault."""
    clean = all_scores(s, s.reading, 0, model)
    out = {"samples": len(s), "stations": len(np.unique(s.station)), "gap_faults": {}}
    out["false_alarms"] = {
        m: {
            rate: {
                name: share_with_range(side(clean, m, sign) > limits[rate][m][sign], s.station)
                for name, sign in (("low", -1), ("high", 1))
            }
            for rate in limits
        }
        for m in METHODS
    }
    for fault in GAP_FAULTS:
        sign = direction(fault)
        bad = all_scores(s, damage(s.reading, fault.kind, fault.size, fault.hours), 0, model)
        rows = {}
        for m in METHODS:
            rows[m] = {"auc": auc_with_range(side(clean, m, sign), side(bad, m, sign), s.station)}
            for rate in limits:
                hit = side(bad, m, sign) > limits[rate][m][sign]
                rows[m][f"caught_{rate}"] = share_with_range(hit, s.station)
        if delays:
            flat = {(m, r): limits[r][m] for m in METHODS for r in limits}
            for m, found in detection_delay(s, fault, flat, model).items():
                for rate, d in found.items():
                    rows[m][f"delay_{rate}"] = d
        out["gap_faults"][fault.key] = rows
    keep = np.random.default_rng(4).choice(len(s), min(len(s), 4000), replace=False)
    r = s.pick(np.sort(keep))
    _, normal = window_scores((np.log1p(r.reading) - r.distance)[:, -LENGTH:], MAIN)
    expected = np.expm1(r.distance + normal[:, None])
    out["rule_faults"] = {
        f.key: rule_result(f.kind, f.size, f.hours, r.reading, expected, r.station)
        for f in RULE_FAULTS
    }
    return out


def _seen_cities() -> list[str]:
    s = load_settings()
    return [c for c in s["data"]["cities"] if c not in s["splits"]["unseen_cities"]]


def _compare_windows(s: Samples) -> dict:
    """AUC of each window length for faults of 1, 3 and 7 days, both directions."""
    clean = all_scores(s, s.reading)
    names = [f"scaled_{w}" for w in (*WINDOWS, "largest")]
    out = {n: {} for n in names}
    for kind, sign in (("low", -1), ("high", 1)):
        for hours in WINDOWS:
            size = 0.3 if kind == "low" else 0.5
            bad = all_scores(s, damage(s.reading, kind, size, hours))
            for n in names:
                a = auc_with_range(sign * clean[n], sign * bad[n], s.station)["value"]
                out[n][f"{kind}_{size:g}_{hours}h"] = a
    for n in names:
        out[n]["mean"] = round(float(np.mean(list(out[n].values()))), 4)
    return out


def length_check(pollutant: str = "pm25") -> dict:
    """Does the classifier still lead when faults last longer or shorter than those it trained on?

    Mean AUC by fault length, for a 30% low and a 50% high fault, on validation data.
    """
    build = load_samples(pollutant, "build", _seen_cities())
    s = load_samples(pollutant, "validation", _seen_cities())
    models = {
        "boosted, trained on the test lengths": fit_boosted(build, any_length=False),
        "boosted, trained on random lengths": fit_boosted(build),
    }
    out = {name: {} for name in ("scaled", *models)}
    for hours in CHECK_LENGTHS:
        found = {name: [] for name in out}
        for kind, size, sign in (("low", 0.3, -1), ("high", 0.5, 1)):
            bad = damage(s.reading, kind, size, hours)
            for name in out:
                m = "scaled" if name == "scaled" else "boosted"
                a, b = (side(all_scores(s, x, 0, models.get(name)), m, sign)
                        for x in (s.reading, bad))  # fmt: skip
                found[name].append(auc_with_range(a, b, s.station)["value"])
        for name in out:
            out[name][f"{hours}h"] = round(float(np.mean(found[name])), 4)
    return out


def _model_file(pollutant):
    return PROCESSED / "samples" / pollutant / "boosted.pkl"


def validate_pollutant(pollutant: str) -> dict:
    import pickle

    model = fit_boosted(load_samples(pollutant, "build", _seen_cities()))
    _model_file(pollutant).write_bytes(pickle.dumps(model))
    s = load_samples(pollutant, "validation", _seen_cities())
    clean = all_scores(s, s.reading, 0, model)
    limits = {"5%": _limits(clean, 0.05), "1%": _limits(clean, 0.01)}
    out = compare(s, model, limits, delays=False)
    out["limits"] = {
        r: {m: {"low": v[-1], "high": v[1]} for m, v in limits[r].items()} for r in limits
    }
    long = s.z_long[~np.isnan(s.z_long)]
    out["long_limits_1%"] = {"low": float(-np.quantile(long, 0.01)),
                             "high": float(np.quantile(long, 0.99))}  # fmt: skip
    out["mean_auc"] = {
        m: round(float(np.mean([f[m]["auc"]["value"] for f in out["gap_faults"].values()])), 4)
        for m in METHODS
    }
    out["windows"] = _compare_windows(s)
    return out


def test_pollutant(pollutant: str) -> dict:
    import pickle

    chosen = json.loads((REPORTS / "validation.json").read_text(encoding="utf-8"))
    limits = {
        r: {m: {-1: v["low"], 1: v["high"]} for m, v in by.items()}
        for r, by in chosen[pollutant]["limits"].items()
    }
    model = pickle.loads(_model_file(pollutant).read_bytes())
    seen = load_samples(pollutant, "test", _seen_cities())
    unseen = load_samples(pollutant, "test", load_settings()["splits"]["unseen_cities"])
    out = {
        "seen_cities": compare(seen, model, limits, delays=True),
        "unseen_cities": compare(unseen, model, limits, delays=True),
        "by_city": {},
    }
    m = chosen["detector_method"]
    for group in (seen, unseen):
        for city in np.unique(group.city):
            c = group.pick(group.city == city)
            clean = all_scores(c, c.reading, 0, model)
            row = {"samples": len(c), "stations": len(np.unique(c.station))}
            for fault in GAP_FAULTS:
                sign = direction(fault)
                damaged = damage(c.reading, fault.kind, fault.size, fault.hours)
                bad = all_scores(c, damaged, 0, model)
                row[fault.key] = {
                    "auc": auc_with_range(side(clean, m, sign), side(bad, m, sign), c.station),
                    "caught_5%": share_with_range(
                        side(bad, m, sign) > limits["5%"][m][sign], c.station
                    ),
                }
            row["false_alarms_5%_low"] = share_with_range(
                side(clean, m, -1) > limits["5%"][m][-1], c.station
            )
            out["by_city"][city] = row
    return out


def _run_cities(pollutants: list[str]) -> None:
    jobs = [(c, p) for p in pollutants for c in load_settings()["data"]["cities"]]
    jobs.sort(key=lambda j: j[0] not in ("Delhi", "Mumbai"))  # the largest first
    with ProcessPoolExecutor(4) as pool:
        for job in [pool.submit(make_city_samples, *j) for j in jobs]:
            job.result()


def _stamp(command: str) -> dict:
    return {"command": command, "made_on": f"{datetime.now(UTC):%Y-%m-%d}"}


def _write_thresholds(chosen: str, results: dict) -> None:
    """Store the detector's limits in config/settings.toml, replacing any earlier ones."""
    text = SETTINGS_FILE.read_text(encoding="utf-8")
    marker = "# Limits chosen on validation data by `python -m aqwatch evaluate`. Not set by hand."
    head, found, tail = text.partition(marker)
    after = tail.partition("\n# end of limits\n")[2] if found else ""
    lines = [marker, ""]
    for p, r in results.items():
        five, one, long = r["limits"]["5%"][chosen], r["limits"]["1%"][chosen], r["long_limits_1%"]
        lines += [
            f"[thresholds.{p}]",
            f"low_check = {five['low']:.3f}     # 5% false alarms",
            f"low_faulty = {one['low']:.3f}    # 1% false alarms",
            f"high_check = {five['high']:.3f}    # 5% false alarms",
            f"high_strong = {one['high']:.3f}   # 1% false alarms",
            f"long_low = {long['low']:.3f}      # 1% false alarms, 30 days against 180 days",
            f"long_high = {long['high']:.3f}     # 1% false alarms, 30 days against 180 days",
            "",
        ]
    body = head.rstrip("\n") + "\n\n" + "\n".join(lines).rstrip("\n") + "\n# end of limits\n"
    SETTINGS_FILE.write_text(body + after, encoding="utf-8", newline="\n")
    load_settings.cache_clear()


def run_validation() -> dict:
    """Stage 1: train, choose the method and the limits. Never touches the test period."""
    pollutants = load_settings()["data"]["pollutants"]
    _run_cities(pollutants)
    with ProcessPoolExecutor(3) as pool:
        lengths = pool.submit(length_check)
        results = dict(zip(pollutants, pool.map(validate_pollutant, pollutants), strict=True))
        lengths = lengths.result()
    auc = results["pm25"]["mean_auc"]
    simplest = choose_simplest(auc, list(METHODS), 0.01)
    if auc[DETECTOR] < max(auc.values()) - 0.01:
        raise SystemExit(f"{DETECTOR} is no longer within 0.01 of the best method: {auc}")
    _write_thresholds(DETECTOR, results)
    out = _stamp("python -m aqwatch evaluate") | {
        "rule": "simplest method whose mean validation AUC for PM2.5 is within 0.01 of the best",
        "simplest_within_margin": simplest,
        "detector_method": DETECTOR,
        "reason": "Ties with the simplest method on AUC and catches more faults at the 1% and 5% "
        "false-alarm limits that the detector works at.",
        "length_check": lengths,
        **results,
    }
    write_json(REPORTS / "validation.json", out)
    for p in pollutants:
        print(p, results[p]["mean_auc"])
    print("lengths", lengths)
    print("simplest within the margin:", METHODS[simplest], "| detector:", METHODS[DETECTOR])
    return out


def run_test() -> dict:
    """Stage 2: score the test period once, with everything already fixed."""
    target = REPORTS / "metrics.json"
    if target.exists():
        raise SystemExit("The test period has already been used: reports/metrics.json exists.")
    pollutants = load_settings()["data"]["pollutants"]
    with ProcessPoolExecutor(2) as pool:
        results = dict(zip(pollutants, pool.map(test_pollutant, pollutants), strict=True))
    chosen = json.loads((REPORTS / "validation.json").read_text(encoding="utf-8"))
    out = _stamp("python -m aqwatch evaluate --test") | {
        "detector_method": chosen["detector_method"],
        "methods": METHODS,
        "faults": {f.key: f.label for f in FAULTS},
        "splits": load_settings()["splits"],
        **results,
    }
    write_json(target, out)
    return out


