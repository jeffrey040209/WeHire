"""Pipeline board columns, panel verdicts and interview times (no database)."""
from datetime import UTC, datetime

import pytest

from app.services import pipeline


@pytest.mark.parametrize("decision, recommendation, upcoming, held, expected", [
    ("reject", "priority_review", True, True, "rejected"),
    ("hold", "standard_review", False, True, "on_hold"),
    ("shortlist", "priority_review", True, True, "scheduled"),  # a later round is booked
    ("shortlist", "priority_review", False, True, "interviewed"),
    ("shortlist", "lower_match", False, False, "shortlisted"),
    ("not_reviewed", "requirement_check", False, False, "screened"),
    ("not_reviewed", "screening_in_progress", False, False, "uploaded"),
    ("not_reviewed", "processing_issue", False, False, "uploaded"),
])
def test_each_application_lands_in_one_column(decision, recommendation, upcoming, held, expected):
    assert pipeline.stage(decision, recommendation, upcoming, held) == expected


def test_panel_verdict_averages_submitted_feedback():
    assert pipeline.verdict([]) is None
    assert pipeline.verdict(["strong_yes", "strong_yes", "yes"]) == "Strong yes"
    assert pipeline.verdict(["yes", "no", "yes"]) == "Yes"
    assert pipeline.verdict(["yes", "no"]) == "Mixed"
    assert pipeline.verdict(["no", "strong_no"]) == "Strong no"


def test_interview_time_is_short_and_in_malaysia_time():
    assert pipeline._short(datetime(2026, 12, 30, 2, 0, tzinfo=UTC)) == "Wed 30 Dec, 10:00"
