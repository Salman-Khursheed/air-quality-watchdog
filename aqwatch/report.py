"""Turn the numbers in reports/*.json into charts, reports/evaluation.md and the README table."""

import json

import numpy as np

from aqwatch.charts import ACCENT, CONTEXT, INK, SECOND, plt, save
from aqwatch.config import REPORTS, ROOT, load_settings

IMAGES = REPORTS / "images"
README = ROOT / "README.md"
MARKS = ("<!-- results start -->", "<!-- results end -->")
NAMES = {"pm25": "PM2.5", "pm10": "PM10"}
METHODS = {
    "own_usual": "1. Own usual level for the hour and month",
    "fixed_gap": "2. Fixed gap from the city median",
    "adaptive": "3. Adaptive gap",
    "scaled": "4. Adaptive gap, scaled (used)",
    "scaled_distance": "5. The same with distance weights",
    "boosted": "6. Gradient-boosted classifier",
}
FAULTS = {
    "low_0.2_72h": "20% too low, 3 days",
    "low_0.3_72h": "30% too low, 3 days",
    "low_0.5_72h": "50% too low, 3 days",
    "high_0.3_72h": "30% too high, 3 days",
    "high_0.5_72h": "50% too high, 3 days",
    "high_1_72h": "100% too high, 3 days",
    "drift_0.5_336h": "Slow drift to 50% too low, 14 days",
    "stuck_0_6h": "Stuck on one value, 6 hours",
    "stuck_0_24h": "Stuck on one value, 24 hours",
    "stuck_0_72h": "Stuck on one value, 3 days",
    "spike_5_1h": "Spike to 5 times, 1 hour",
    "spike_5_2h": "Spike to 5 times, 2 hours",
    "silent_0_12h": "Silent, 12 hours",
    "silent_0_48h": "Silent, 48 hours",
}


def load(name: str) -> dict:
    return json.loads((REPORTS / f"{name}.json").read_text(encoding="utf-8"))


def pct(x: dict | float, digits: int = 0) -> str:
    """A share as a percentage, with its 95% range when it has one."""
    if not isinstance(x, dict):
        return f"{100 * x:.{digits}f}%"
    a, b, c = (f"{100 * x[k]:.{digits}f}" for k in ("value", "low", "high"))
    return f"{a}% ({b} to {c})"


def auc(x: dict) -> str:
    return f"{x['value']:.2f} ({x['low']:.2f} to {x['high']:.2f})"


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in lines)


def mean_auc(group: dict, method: str) -> float:
    return float(np.mean([f[method]["auc"]["value"] for f in group["gap_faults"].values()]))


# ---------------------------------------------------------------- charts


def draw_methods(validation: dict, metrics: dict) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    names = [METHODS[m] for m in METHODS]
    for shift, values, color, label in (
        (-0.14, [validation["pm25"]["mean_auc"][m] for m in METHODS], CONTEXT, "validation 2025"),
        (0.14, [mean_auc(metrics["pm25"]["seen_cities"], m) for m in METHODS], ACCENT, "test 2026"),
    ):
        y = np.arange(len(names)) + shift
        ax.plot(values, y, "o", color=color, ms=8, label=label)
        if color == ACCENT:
            for v, at in zip(values, y, strict=True):
                ax.annotate(f"{v:.3f}", (v, at), (8, -4), textcoords="offset points", color=INK)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.set_xlim(0.7, 0.95)
    ax.set_xlabel("average AUC over seven faults (0.5 is guessing, 1 is perfect)")
    ax.set_title("How well each method separates faults from normal days, PM2.5")
    ax.legend(loc="lower left")
    save(fig, IMAGES / "method_comparison.png")


def _caught(group: dict, fault: str) -> dict:
    if fault in group["gap_faults"]:
        return group["gap_faults"][fault]["scaled"]["caught_5%"]
    return group["rule_faults"][fault]["caught"]


def draw_caught(metrics: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.4), sharey=True, layout="constrained")
    for ax, (p, name) in zip(axes, NAMES.items(), strict=True):
        for shift, group, color, label in (
            (-0.15, "seen_cities", ACCENT, "cities used in design"),
            (0.15, "unseen_cities", SECOND, "unseen cities"),
        ):
            got = [_caught(metrics[p][group], f) for f in FAULTS]
            v, lo, hi = (100 * np.array([g[k] for g in got]) for k in ("value", "low", "high"))
            y = np.arange(len(FAULTS)) + shift
            ax.hlines(y, lo, hi, color=color, lw=2)
            ax.plot(v, y, "o", color=color, ms=6, label=label)
        ax.set_yticks(range(len(FAULTS)), FAULTS.values())
        ax.set_xlim(0, 103)
        ax.set_title(name)
        ax.set_xlabel("% of faults caught, with 95% range")
    axes[0].invert_yaxis()
    axes[0].legend(loc="lower left")
    save(fig, IMAGES / "faults_caught.png")


def draw_cities(metrics: dict) -> None:
    fault = "low_0.5_72h"
    cities = {c: v[fault]["caught_5%"] for c, v in metrics["pm25"]["by_city"].items()}
    order = sorted(cities, key=lambda c: -cities[c]["value"])
    fig, ax = plt.subplots(figsize=(8, 6))
    for i, c in enumerate(order):
        ax.hlines(i, 100 * cities[c]["low"], 100 * cities[c]["high"], color=CONTEXT, lw=4)
        ax.plot(100 * cities[c]["value"], i, "o", color=ACCENT, ms=8)
    unseen = load_settings()["splits"]["unseen_cities"]
    ax.set_yticks(range(len(order)), [c + (" *" if c in unseen else "") for c in order])
    ax.invert_yaxis()
    ax.set_xlim(0, 103)
    ax.set_xlabel("% caught, with 95% range.  * city not used in design")
    ax.set_title("Readings halved for three days: share caught in each city, PM2.5")
    save(fig, IMAGES / "caught_by_city.png")


# ---------------------------------------------------------------- text


def fault_table(metrics: dict, p: str, group: str) -> str:
    g = metrics[p][group]
    rows = []
    for f, x in g["gap_faults"].items():
        s = x["scaled"]
        hours = s["delay_5%"]["median_hours"]
        rows.append([FAULTS[f], auc(s["auc"]), pct(s["caught_5%"]), pct(s["caught_1%"]),
                     "" if hours is None else f"{hours:.0f}"])  # fmt: skip
    head = ["Fault", "AUC", "Caught at the 5% limit", "Caught at the 1% limit",
            "Hours until found (median, 5% limit)"]  # fmt: skip
    return table(head, rows)


def rule_table(metrics: dict, p: str) -> str:
    a, b = (metrics[p][g]["rule_faults"] for g in ("seen_cities", "unseen_cities"))
    rows = [[FAULTS[f], pct(a[f]["caught"]), pct(b[f]["caught"]),
             pct(a[f]["false_alarms"], 1)] for f in a]  # fmt: skip
    return table(["Fault", "Caught", "Caught, unseen cities", "False alarms"], rows)


def method_table(validation: dict, metrics: dict) -> str:
    rows = []
    for m, name in METHODS.items():
        rows.append([name] + [f"{x:.3f}" for p in NAMES for x in (
            validation[p]["mean_auc"][m], mean_auc(metrics[p]["seen_cities"], m),
            mean_auc(metrics[p]["unseen_cities"], m))])  # fmt: skip
    head = ["Method"] + [f"{NAMES[p]} {x}" for p in NAMES for x in
                         ("validation", "test", "unseen cities")]  # fmt: skip
    return table(head, rows)


def limit_table(validation: dict, metrics: dict) -> str:
    """Why method 4 was picked over 3: what each catches on validation data at fixed limits."""
    v = validation["pm25"]["gap_faults"]
    rows = [[METHODS[m], *(pct(v[f][m][k]["value"]) for k in ("caught_5%", "caught_1%")
                           for f in ("low_0.3_72h", "low_0.5_72h"))]
            for m in ("adaptive", "scaled", "boosted")]  # fmt: skip
    return table(["Method (validation, PM2.5)", "30% low at 5%", "50% low at 5%", "30% low at 1%",
                  "50% low at 1%"], rows)  # fmt: skip


def city_table(metrics: dict) -> str:
    unseen = load_settings()["splits"]["unseen_cities"]
    rows = [
        [c + (" *" if c in unseen else ""), v["stations"],
         *(pct(v[f]["caught_5%"]) for f in ("low_0.3_72h", "low_0.5_72h", "high_0.5_72h"))]
        for c, v in sorted(metrics["pm25"]["by_city"].items())
    ]  # fmt: skip
    return table(["City", "Stations", "30% too low", "50% too low", "50% too high"], rows)


def summary_table(metrics: dict) -> str:
    """The short table for the README."""
    a, b = (metrics["pm25"][g] for g in ("seen_cities", "unseen_cities"))
    keys = ("low_0.2_72h", "low_0.3_72h", "low_0.5_72h", "high_0.5_72h", "drift_0.5_336h",
            "stuck_0_6h", "spike_5_1h", "silent_0_12h")  # fmt: skip
    rows = [[FAULTS[f], pct(_caught(a, f)), pct(_caught(b, f))] for f in keys]
    return table(["Artificial fault added to 2026 PM2.5 data", "Caught", "Caught, unseen cities"],
                 rows)  # fmt: skip


def evaluation_text(metrics: dict, validation: dict, real: dict) -> str:
    s = load_settings()["splits"]
    seen, unseen = metrics["pm25"]["seen_cities"], metrics["pm25"]["unseen_cities"]
    fa = seen["false_alarms"]["scaled"]
    low30, low50 = (seen["gap_faults"][f]["scaled"] for f in ("low_0.3_72h", "low_0.5_72h"))
    u50, u30 = (pct(unseen["gap_faults"][f]["scaled"]["caught_5%"]["value"])
                for f in ("low_0.5_72h", "low_0.3_72h"))  # fmt: skip
    low20 = seen["gap_faults"]["low_0.2_72h"]["scaled"]
    lengths = validation["length_check"]
    names = ("scaled", "boosted, trained on the test lengths", "boosted, trained on random lengths")
    length_rows = [[n.replace("scaled", "4. Adaptive gap, scaled").replace("boosted", "6. Boosted"),
                    *(f"{lengths[n][h]:.2f}" for h in lengths[n])] for n in names]  # fmt: skip
    r, counts = real["review"], real["review"]["counts"]
    embassy = [[c, f"{e['hours']:,}", f"{e['first']} to {e['last']}",
                e["correlation_hourly"], e["correlation_daily"], e["embassy_mean"],
                f"{e['average_gap']:+}"] for c, e in real["embassy"].items()]  # fmt: skip
    days = [[d["city"], d["day"], d["all_stations"], d["without_flagged"], f"{d['change_pct']:+}%",
             f"{d['flagged']} of {d['stations']}"]
            for d in real["city_averages"]["largest_single_days"]]  # fmt: skip
    cities = real["city_averages"]["cities"]
    biggest = sorted(cities, key=lambda c: -abs(cities[c]["year_average_without"]
                                                / cities[c]["year_average"] - 1))[:5]  # fmt: skip
    years = [[c, cities[c]["year_average"], cities[c]["year_average_without"],
              f"{cities[c]['days_with_a_flag_pct']}%"] for c in biggest]  # fmt: skip
    lowest = min(real["embassy"], key=lambda c: real["embassy"][c]["average_gap"])
    left_out = sorted(set(load_settings()["data"]["cities"]) - set(metrics["pm25"]["by_city"]))
    return f"""# Evaluation

Made by `python -m aqwatch report` from `metrics.json`, `validation.json` and `realworld.json` in
this folder. The test period was scored once, on {metrics["made_on"]}, after every choice was fixed.

## In short

- **Large faults are found, small ones often are not.** When PM2.5 readings are halved for three
  days, {pct(low50["caught_5%"])} of cases are flagged. At 30% too low it is
  {pct(low30["caught_5%"])}, and at 20% too low only {pct(low20["caught_5%"])}. A station that
  reads a little low for a few days will usually go unnoticed.
- **It works in cities it was not built on.** In {", ".join(s["unseen_cities"])}, which were kept
  out of every choice, the first two are caught {u50} and {u30} of the time.
- **Flags are a reason to look, not proof.** Of the {r["alerts"]} strongest real alerts of 2026,
  one reviewer judged {counts["clear fault"]} to be clear faults, {counts["possible"]} possible and
  {counts["looks real"]} probably real readings.

Figures in brackets are 95% ranges, found by drawing the stations again at random many times.

## How it was tested

| Data | Used for |
|---|---|
| {s["build"][0]} to {s["build"][1]} (end not included) | building methods 1, 2 and 6 |
| {s["validation"][0]} to {s["validation"][1]} | comparing methods and choosing limits |
| {s["test"][0]} to {s["test"][1]} | one final test |
| {", ".join(s["unseen_cities"])}, all dates | kept out until the final test |

Real readings were damaged on purpose, in µg/m³, at {seen["samples"]:,} moments at
{seen["stations"]} stations ({unseen["samples"]:,} moments at {unseen["stations"]} stations in the
unseen cities). Each method was asked to tell the damaged readings from the untouched ones. The same
moments without damage give the false alarms.

**AUC** is the chance that a damaged case gets a higher score than an untouched one: 0.5 is
guessing, 1 is perfect. **The 5% limit** is the score that 5% of untouched validation cases passed,
and gives the status "needs checking". It is set separately for low and for high readings, so
together about twice as many are flagged. **The 1% limit** gives "probably faulty" for low readings.

## Six methods compared

{method_table(validation, metrics)}

![Average AUC of six methods](images/method_comparison.png)

The rule was to take the simplest method whose validation AUC is within 0.01 of the best. Methods 3
and 4 tie on that measure, and method 3 is simpler. Method 4 is used anyway, because the detector
has to work at fixed limits, and there it catches more of the hard cases:

{limit_table(validation, metrics)}

Method 3 is better at one thing, halved readings at the 5% limit. Distance weights (method 5) and a
learned classifier (method 6) did not beat it on this comparison, so neither is used.

**A catch with the classifier.** Trained only on faults of the test's own length, it looked best at
three days and did badly at other lengths. Trained on random lengths, it was fairer everywhere and
clearly better than the chosen method on faults of one day. AUC by length of fault:

{table(["Method", *lengths["scaled"]], length_rows)}

The chosen method looks at three days at a time, so it is slow to see one-day faults.

## Test results for the chosen method

### PM2.5, {seen["stations"]} stations in the cities used for design

{fault_table(metrics, "pm25", "seen_cities")}

### PM2.5, {unseen["stations"]} stations in the unseen cities

{fault_table(metrics, "pm25", "unseen_cities")}

### PM10, cities used for design

{fault_table(metrics, "pm10", "seen_cities")}

### PM10, unseen cities

{fault_table(metrics, "pm10", "unseen_cities")}

### Simple rules, PM2.5

{rule_table(metrics, "pm25")}

### Simple rules, PM10

{rule_table(metrics, "pm10")}

Stuck and silent stations are always caught because the rule looks for exactly what was added. Their
false alarms are real stuck or silent runs already in the data. Spikes are missed when the air was
so clean that five times the reading is still less than 50 µg/m³ above it.

![Share of faults caught](images/faults_caught.png)

### False alarms on the test period, PM2.5

{table(["Limit", "Low side", "High side"], [
    ["5%", pct(fa["5%"]["low"], 1), pct(fa["5%"]["high"], 1)],
    ["1%", pct(fa["1%"]["low"], 1), pct(fa["1%"]["high"], 1)]])}

The limits held on new data on the low side. The high side gave slightly more alarms than intended.

## By city, PM2.5 at the 5% limit

{city_table(metrics)}

\\* not used for any choice. Cities with few stations have wide ranges. Not scored, because too few
stations there have readings from the build period: {", ".join(left_out)}.

![Share caught in each city](images/caught_by_city.png)

## Main weakness

Nobody has marked which past readings were faulty. The "untouched" periods almost certainly contain
real faults, so some of what counts here as a false alarm is a correct one, and the true false-alarm
rate is not known. Artificial faults are also tidier than real ones.

## Checks against the real world

### The {r["alerts"]} strongest alerts of 2026

At most one alert per station, PM2.5, LOW and HIGH. Verdicts are one reviewer's judgement from
charts, not confirmed with the station operators. Every verdict and its reason is in
[real_alerts_review.csv](real_alerts_review.csv), with charts in
[1](images/real_alerts_1.png), [2](images/real_alerts_2.png), [3](images/real_alerts_3.png),
[4](images/real_alerts_4.png) and [5](images/real_alerts_5.png).

{table(["", "Clear fault", "Possible", "Looks real"], [
    [c, *(r["by_code"].get(f"{c} {v}", 0) for v in ("clear fault", "possible", "looks real"))]
    for c in ("LOW", "HIGH")])}

LOW alerts were far more often clear faults than HIGH ones, which is why HIGH never goes above
"needs checking". Some alerts were wrong for a telling reason: when a station recovers from a long
fault, its return to normal can look like a new problem.

### US Embassy and consulate monitors

What the neighbours suggest at each monitor's location (with distance weights) against what the
monitor read, PM2.5 in µg/m³:

{table(["City", "Hours", "Dates", "Correlation, hourly", "Correlation, daily", "Monitor average",
        "Average gap"], embassy)}

The estimate follows the independent monitors well from day to day. It is lower than the monitor
in every city, most of all in {lowest}, so it is better for spotting change than for
giving an exact level.

### What flagged stations do to a city's average

Average PM2.5 with every station, and without stations that were probably faulty that day. Only
readings that are too low, stuck or impossible can be "probably faulty", so leaving them out mostly
raises the average.

Largest effect on the 2026 average:

{table(["City", "All stations", "Without flagged", "Days with a flag"], years)}

Largest effect on one day:

{table(["City", "Day", "All stations", "Without flagged", "Change", "Flagged"], days)}

Over a year the effect is small. On a single day in a city with few stations it can be large.
"""


def fill_readme(text: str, metrics: dict) -> str:
    """Put the summary table between the two marks."""
    before, rest = text.split(MARKS[0])
    after = rest.split(MARKS[1])[1]
    return f"{before}{MARKS[0]}\n{summary_table(metrics)}\n{MARKS[1]}{after}"


def write_reports() -> None:
    metrics, validation, real = load("metrics"), load("validation"), load("realworld")
    draw_methods(validation, metrics)
    draw_caught(metrics)
    draw_cities(metrics)
    (REPORTS / "evaluation.md").write_text(
        evaluation_text(metrics, validation, real), encoding="utf-8", newline="\n"
    )
    README.write_text(
        fill_readme(README.read_text(encoding="utf-8"), metrics), encoding="utf-8", newline="\n"
    )
    print("wrote reports/evaluation.md and the table in README.md")
