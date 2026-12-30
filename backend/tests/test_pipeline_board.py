"""Pipeline board columns, panel verdicts and interview times (no database)."""
from datetime import UTC, datetime
from types import SimpleNamespace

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


def test_an_offer_after_the_latest_round_has_its_own_column():
    assert pipeline.stage("shortlist", "priority_review", False, True, "offer") == "offer"
    assert pipeline.stage("shortlist", "priority_review", False, True, "next_round") == "interviewed"
    assert pipeline.stage("shortlist", "priority_review", True, True, None) == "scheduled"  # another round booked after the offer
    assert pipeline.stage("reject", "priority_review", False, True, "offer") == "rejected"  # a later staff decision wins


def test_panel_verdict_averages_submitted_feedback():
    assert pipeline.verdict([]) is None
    assert pipeline.verdict(["strong_yes", "strong_yes", "yes"]) == "Strong yes"
    assert pipeline.verdict(["yes", "no", "yes"]) == "Yes"
    assert pipeline.verdict(["yes", "no"]) == "Mixed"
    assert pipeline.verdict(["no", "strong_no"]) == "Strong no"


def test_interview_time_is_short_and_in_malaysia_time():
    assert pipeline._short(datetime(2026, 12, 30, 2, 0, tzinfo=UTC)) == "Wed 30 Dec, 10:00"


def test_card_opens_the_next_interview_else_the_latest_held_one():
    now = datetime(2026, 12, 30, tzinfo=UTC)
    held = SimpleNamespace(id=1, starts_at=datetime(2026, 12, 20, tzinfo=UTC))
    later = SimpleNamespace(id=2, starts_at=datetime(2026, 12, 28, tzinfo=UTC))
    booked = SimpleNamespace(id=3, starts_at=datetime(2027, 1, 5, tzinfo=UTC))
    assert pipeline.interview_for([held, booked], [], now) is booked
    assert pipeline.interview_for([held], [later], now) is later  # feedback was given on a later round
    assert pipeline.interview_for([], [], now) is None


def test_next_step_follows_the_latest_held_round():
    now = datetime(2026, 12, 30, tzinfo=UTC)
    first = SimpleNamespace(id=1, starts_at=datetime(2026, 12, 20, tzinfo=UTC), decision="next_round")
    second = SimpleNamespace(id=2, starts_at=datetime(2026, 12, 28, tzinfo=UTC), decision=None)
    booked = SimpleNamespace(id=3, starts_at=datetime(2027, 1, 5, tzinfo=UTC), decision=None)
    assert pipeline.next_step([first], None, now) == "next_round"
    assert pipeline.next_step([first, second], None, now) == "decide"  # the later round still needs a decision
    assert pipeline.next_step([first, booked], booked, now) is None  # the next round is booked
    assert pipeline.next_step([SimpleNamespace(id=4, starts_at=first.starts_at, decision="offer")], None, now) == "offer"
    assert pipeline.next_step([SimpleNamespace(id=5, starts_at=first.starts_at, decision="hold")], None, now) is None
    assert pipeline.next_step([], None, now) is None


def test_an_accepted_offer_is_hired_and_a_prepared_offer_waits_in_offer():
    assert pipeline.stage("shortlist", "priority_review", False, True, None, "accepted") == "hired"
    assert pipeline.stage("shortlist", "priority_review", True, True, None, "accepted") == "hired"
    assert pipeline.stage("shortlist", "priority_review", False, True, None, "draft") == "offer"
    assert pipeline.stage("shortlist", "priority_review", False, True, "decide", "sent") == "offer"
    assert pipeline.stage("reject", "priority_review", False, True, None, "declined") == "rejected"
    assert pipeline.stage("reject", "priority_review", False, True, None, "accepted") == "rejected"  # a later staff decision wins
