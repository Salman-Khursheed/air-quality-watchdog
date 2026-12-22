from aqwatch.config import REPORTS
from aqwatch.report import MARKS, README, evaluation_text, fill_readme
from aqwatch.results import load, pct


def test_percentages_show_their_range():
    assert pct({"value": 0.856, "low": 0.8, "high": 0.904}) == "86% (80 to 90)"
    assert pct(0.0123, 1) == "1.2%"


def test_evaluation_matches_the_numbers_behind_it():
    text = evaluation_text(load("metrics"), load("validation"), load("realworld"))
    assert (REPORTS / "evaluation.md").read_text(encoding="utf-8") == text


def test_readme_table_matches_the_numbers_behind_it():
    text = README.read_text(encoding="utf-8")
    assert MARKS[0] in text and fill_readme(text, load("metrics")) == text
