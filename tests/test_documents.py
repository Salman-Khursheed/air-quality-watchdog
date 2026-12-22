"""Numbers typed into the documents must match the files in reports/, and links must work."""

import re

import pytest

from aqwatch.config import ROOT, load_settings
from aqwatch.results import caught_at_5, load, mean_auc, pct, summary_table

METRICS, REAL = load("metrics"), load("realworld")
SEEN, UNSEEN = (METRICS["pm25"][g] for g in ("seen_cities", "unseen_cities"))


def words(name):
    return " ".join((ROOT / name).read_text(encoding="utf-8").replace("\n> ", " ").split())


def share(group, fault):
    return pct(caught_at_5(group, fault)["value"])


def test_readme_matches_the_reports():
    text, counts = words("README.md"), REAL["review"]["counts"]
    assert " ".join(summary_table(METRICS).split()) in text
    assert (
        f"Of the {REAL['review']['alerts']} strongest real alerts of 2026, one reviewer judged "
        f"{counts['clear fault']} to be clear faults, {counts['possible']} possible and "
        f"{counts['looks real']} probably real readings"
    ) in text
    alarms = SEEN["false_alarms"]["scaled"]["5%"]
    low, high = (pct(alarms[k]["value"]) for k in ("low", "high"))
    assert f"about {low} of ordinary moments are flagged as low and {high} as high" in text
    assert f"in {len(load_settings()['data']['cities'])} cities" in text


def test_how_to_explain_matches_the_reports():
    text = words("docs/HOW_TO_EXPLAIN.md")
    half, third, drift = (share(SEEN, f) for f in ("low_0.5_72h", "low_0.3_72h", "drift_0.5_336h"))
    code = REAL["review"]["by_code"]
    total = {c: sum(n for k, n in code.items() if k.startswith(c)) for c in ("LOW", "HIGH")}
    boosted, scaled = (mean_auc(SEEN, m) for m in ("boosted", "scaled"))
    daily = [c["correlation_daily"] for c in REAL["embassy"].values()]
    city = REAL["city_averages"]["cities"]["Bengaluru"]
    for expected in (
        f"It catches {half} of three-day faults that halve the reading",
        f"30% too low were caught in only {third}",
        f"{code['LOW clear fault']} of {total['LOW']} low ones were clear faults, "
        f"against {code['HIGH clear fault']} of {total['HIGH']} high ones",
        f"average test AUC {boosted:.3f} against {scaled:.3f}",
        f"over 14 days was caught in {drift} of cases",
        f"Halved readings were caught there in {share(UNSEEN, 'low_0.5_72h')} of cases",
        f"correlation {min(daily):.2f} to {max(daily):.2f}",
        f"at most from {city['year_average']} to {city['year_average_without']} in 2026",
    ):
        assert expected in text, expected


def test_worked_example_matches_the_report():
    text, e = words("docs/METHOD.md"), load("worked_example")
    for name, value in e["neighbours"].items():
        assert f"| {name} | {value:g} |" in text
    for key in ("read", "neighbour_median", "gap_this_hour", "gap_72h", "normal_gap", "change",
                "usual_change", "z", "needs_checking_beyond", "highest_score"):  # fmt: skip
        assert str(e[key]) in text, key
    limits = load_settings()["thresholds"]["pm25"]
    for key, sign in (("low_check", "−"), ("low_faulty", "−"), ("high_check", "")):
        assert f"{sign}{limits[key]:.2f}" in text


@pytest.mark.parametrize("path", sorted(ROOT.glob("*.md")) + sorted(ROOT.glob("docs/*.md")))
def test_local_links_work(path):
    for link in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
        if not link.startswith(("http", "#")):
            assert (path.parent / link.split("#")[0]).exists(), link
