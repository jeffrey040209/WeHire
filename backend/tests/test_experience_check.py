"""Resume employment dates vs candidate-confirmed experience; deterministic, no DB."""
from datetime import date
from types import SimpleNamespace
import pytest
from app.services import experience_check as check

NOW = date(2026, 12, 8)


@pytest.mark.parametrize("text,end,expected", [
    ("Nov 2025", False, (2025, 11)), ("September, 2024", False, (2024, 9)), ("2023-07", False, (2023, 7)),
    ("07/2023", False, (2023, 7)), ("2021", False, (2021, 1)), ("2021", True, (2021, 12)),
    ("Present", True, (2026, 12)), ("Summer 2020", False, None), ("", False, None), (None, False, None),
])
def test_parse(text, end, expected):
    assert check.parse(text, end=end, now=NOW) == expected


def test_months_merge_overlaps_and_open_ends():
    assert check.resume_months([("2020", "2021"), ("Mar 2021", "06/2022")], now=NOW) == 30
    assert check.resume_months([("Jun 2026", None)], now=NOW) == 7
    assert check.resume_months([("sometime", "2022")], now=NOW) is None


def test_tolerance_accepts_similar_experience():
    # 6 months for a 1 year minimum is accepted (50% tolerance).
    assert check.assess(1, [("Jul 2026", "Dec 2026")], now=NOW) is None
    assert check.assess(1, [("Aug 2026", "Dec 2026")], now=NOW) == {
        "required_years": 1, "resume_months": 5, "accepted_minimum_months": 6}
    # Internship-only resume against a 3 year minimum is flagged.
    assert check.assess(3, [("Nov 2025", "Apr 2026")], now=NOW)["resume_months"] == 6
    assert check.assess(3, [], now=NOW)["resume_months"] == 0


def test_unclear_data_never_flags():
    assert check.assess(3, None, now=NOW) is None
    assert check.assess(3, [("unclear", "Apr 2026")], now=NOW) is None
    assert check.assess(0, [], now=NOW) is None and check.assess(None, [], now=NOW) is None


def result(*rules):
    return {"state": "met", "counts": {"met": len(rules), "not_met": 0, "unknown": 0}, "rules": list(rules)}


def rule(name, requirement, state="met"):
    return {"rule_id": 1, "name": name, "requirement": requirement, "state": state, "reason": "all_conditions_confirmed"}


def test_apply_downgrades_only_experience_rules(monkeypatch):
    monkeypatch.setattr(check, "employment_periods", lambda db, app_id: [("Nov 2025", "Apr 2026")])
    original = result(rule("Minimum experience", "At least 3 years of professional experience."),
                      rule("Minimum CGPA", "CGPA of 3.0 or above."))
    checked = check.apply(None, 1, SimpleNamespace(min_experience_years=3), original)
    assert checked["state"] == "unknown" and checked["counts"] == {"met": 1, "not_met": 0, "unknown": 1}
    assert checked["rules"][0]["reason"] == check.REASON and checked["rules"][0]["resume_check"]["resume_months"] == 6
    assert checked["rules"][1]["state"] == "met" and original["rules"][0]["state"] == "met"


def test_apply_returns_same_object_when_not_flagged(monkeypatch):
    monkeypatch.setattr(check, "employment_periods", lambda db, app_id: [("2020", "Present")])
    original = result(rule("Minimum experience", "3 years"))
    assert check.apply(None, 1, SimpleNamespace(min_experience_years=3), original) is original
    no_rule = result(rule("Minimum CGPA", "3.0"))
    assert check.apply(None, 1, SimpleNamespace(min_experience_years=3), no_rule) is no_rule
