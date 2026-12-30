"""Interview feedback: the form an interview rates, each interviewer's feedback, who may see whose, and personal links."""
import re
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from sqlalchemy import select

from app.models import Interview, InterviewCompetencies, InterviewFeedback, InterviewQuestionBank, ScreeningDecision
from app.schemas.interview import Interviewer
from app.schemas.interview_feedback import Answer, FeedbackEdit
from app.services import google_workspace as google, interview_feedback as service, interviews


def test_interviewers_are_known_by_email_else_by_name():
    assert service.interviewer_key({"name": "Nur Aisyah", "email": " Aisyah@Example.com "}) == "aisyah@example.com"
    assert service.interviewer_key({"name": "  Marcus   LIM ", "email": None}) == "name:marcus lim"


@pytest.mark.parametrize("name, kind", [("Technical interview", "technical"), ("HR & culture", "hr"),
    ("Tech + culture fit", "both"), ("First interview", None), ("Final interview", None)])
def test_the_round_name_suggests_a_form(name, kind):
    assert service._suggest(name) == kind


def test_an_answer_is_a_rating_or_didnt_ask():
    assert Answer(rating=3, heard=[2, 0, 2]).heard == [0, 2]
    with pytest.raises(ValidationError):
        Answer(rating=2, skipped=True)
    with pytest.raises(ValidationError):
        Answer(rating=5)
    with pytest.raises(ValidationError):
        FeedbackEdit(revision=0, answers={"BAD": {}})


def test_submitting_needs_every_item_settled_and_an_overall_answer():
    form = SimpleNamespace(items=[{"key": "ta1b2c3d4"}, {"key": "hz9y8x7w6"}])
    assert service._missing(form, {}, None) == ["rate 2 more questions or competencies, or mark them Didn't ask",
                                                 "choose an overall answer"]
    skipped = {"ta1b2c3d4": {"rating": None, "skipped": True}, "hz9y8x7w6": {"rating": None, "skipped": True}}
    assert service._missing(form, skipped, "yes") == ["rate at least one"]
    done = {**skipped, "ta1b2c3d4": {"rating": 3, "skipped": False}}
    assert service._missing(form, done, "yes") == []


# ---------- through the API, on both database backends ----------

from test_auth import ORIGIN, harness  # noqa: E402,F401

QUESTIONS = [
    {"key": "qa1b2c3d", "skill": "Workflow automation", "type": "scenario", "question": "How would you automate leave requests?",
     "answer": "Trigger, validate, write, alert.", "solution": "", "key_points": ["Picks a trigger", "Validates fields", "Handles failures"],
     "answer_levels": ["Weak", "Partial", "Good", "Excellent"], "red_flags": ["No validation"], "follow_ups": [], "source": "staff"},
    {"key": "qd4e5f6a", "skill": "APIs", "type": "concept", "question": "Webhook or polling?", "answer": "Push versus pull.",
     "solution": "", "key_points": ["Push", "Pull"], "answer_levels": [], "red_flags": [], "follow_ups": [], "source": "staff"},
]
COMPETENCY = {"key": "c0ffee12", "name": "Communication", "description": "Explains clearly.", "question": "Tell me about a time…"}
# The signed-in staff member is on this panel as a hiring manager, so they rate (HR only views; see the HR test).
PANEL = [{"name": "Hr Example", "role": "Hiring Manager", "email": "hr@example.com"},
         {"name": "Nur Aisyah", "role": "Senior engineer", "email": "aisyah@example.com"},
         {"name": "Marcus Lim", "role": "Tech lead"}]


def signed_in(h):
    assert h.login(who="hr").status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}


def interview(h, *, starts=None, round_name="Technical interview", panel=PANEL):
    vacancy = h.vacancies[0]
    h.db.add(InterviewQuestionBank(vacancy_id=vacancy.id, level="", revision=1, questions=QUESTIONS))
    h.db.add(InterviewCompetencies(vacancy_id=vacancy.id, technical=[], competencies=[COMPETENCY], status="approved", revision=1))
    row = Interview(application_id=h.applications["bob"].id, vacancy_id=vacancy.id, created_by_id=h.users["hr"].id,
        round_name=round_name, duration_seconds=3600, mode="online", interviewers=panel, documents=[], preparation=[], agenda=[],
        starts_at=starts or datetime.now(UTC) - timedelta(hours=1))
    h.db.add(row)
    h.db.commit()
    return row


def complete(revision, **extra):
    return {"revision": revision, "recommendation": "yes", "summary": "Solid.", "submit": True,
            "answers": {"tqa1b2c3d": {"rating": 3, "heard": [0, 1]}, "tqd4e5f6a": {"skipped": True},
                        "hc0ffee12": {"rating": 4, "note": "Clear\nand calm."}}, **extra}


def link_headers(path):
    return {"X-Feedback-Link": path.removeprefix("/feedback/")}


def test_staff_choose_the_form_fill_it_in_and_ratings_stay_hidden_until_submitted(harness):
    h = harness
    headers = signed_in(h)
    row = interview(h)
    url = f"/staff/interviews/{row.id}/feedback"

    first = h.client.get(url).json()
    assert first["form"] is None and first["me"] == "hr@example.com" and first["can_change_form"] is True
    assert first["choices"]["suggested"] == "technical" and first["choices"]["technical"]["count"] == 2
    assert first["choices"]["hr"]["count"] == 1 and "items" not in first["choices"]["technical"]
    assert [p["key"] for p in first["panel"]] == ["hr@example.com", "aisyah@example.com", "name:marcus lim"]
    assert h.client.put(url, json={"interviewer": "hr@example.com", "revision": 0}, headers=headers).status_code == 409

    chosen = h.client.put(f"{url}/form", json={"kind": "both"}, headers=headers)
    assert chosen.status_code == 200, chosen.text
    items = chosen.json()["form"]["items"]
    assert [i["key"] for i in items] == ["tqa1b2c3d", "tqd4e5f6a", "hc0ffee12"] and items[0]["levels"] == ["Weak", "Partial", "Good", "Excellent"]
    assert items[2]["section"] == "hr" and items[2]["description"] == "Explains clearly."

    # A draft, then a stale save, an incomplete submit and an unknown key are refused.
    draft = h.client.put(url, json={"interviewer": "hr@example.com", "revision": 0,
                                    "answers": {"tqa1b2c3d": {"rating": 2}, "tqd4e5f6a": {}}}, headers=headers)
    assert draft.status_code == 200, draft.text
    mine = draft.json()["panel"][0]
    assert mine["status"] == "draft" and mine["feedback"]["revision"] == 1 and list(mine["feedback"]["answers"]) == ["tqa1b2c3d"]
    assert h.client.put(url, json={"interviewer": "hr@example.com", "revision": 0}, headers=headers).status_code == 409
    partial = h.client.put(url, json={"interviewer": "hr@example.com", "revision": 1, "submit": True}, headers=headers)
    assert partial.status_code == 422 and partial.json()["detail"].startswith("Before you submit, rate 3 more")
    unknown = {"interviewer": "hr@example.com", "revision": 1, "answers": {"tzzzz9999": {"rating": 1}}}
    assert h.client.put(url, json=unknown, headers=headers).status_code == 409
    beyond = {"interviewer": "hr@example.com", "revision": 1, "answers": {"tqd4e5f6a": {"rating": 1, "heard": [5]}}}
    assert h.client.put(url, json=beyond, headers=headers).status_code == 422
    assert h.client.put(f"{url}/form", json={"kind": "hr"}, headers=headers).status_code == 409

    # Aisyah fills hers in through her link and submits.
    made = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()
    assert made["path"].startswith("/feedback/") and made["feedback"]["panel"][1]["link"]["state"] == "active"
    public = h.client.get("/interview-feedback", headers=link_headers(made["path"]))
    assert public.status_code == 200 and public.json()["interviewer"]["name"] == "Nur Aisyah" and public.json()["can_edit"]
    assert "hr@example.com" not in public.text and "Marcus" not in public.text and "bob@example.com" not in public.text
    sent = h.client.put("/interview-feedback", json=complete(0), headers=link_headers(made["path"]))
    assert sent.status_code == 200 and sent.json()["feedback"]["status"] == "submitted" and not sent.json()["can_edit"]
    assert h.client.put("/interview-feedback", json=complete(1), headers=link_headers(made["path"])).status_code == 409

    # Until HR submits their own, Aisyah's ratings are hidden and HR can't enter anyone else's.
    hidden = h.client.get(url).json()
    aisyah = hidden["panel"][1]
    assert hidden["hidden"] == 1 and aisyah["status"] == "submitted" and aisyah["feedback"] is None and aisyah["via"] == "link"
    blocked = h.client.put(url, json={"interviewer": "name:marcus lim", "revision": 0}, headers=headers)
    assert blocked.status_code == 403
    done = h.client.put(url, json={"interviewer": "hr@example.com", **complete(1)}, headers=headers)
    assert done.status_code == 200, done.text
    after = done.json()
    assert after["hidden"] == 0 and after["panel"][1]["feedback"]["answers"]["hc0ffee12"]["note"] == "Clear\nand calm."
    assert after["panel"][0]["via"] == "self" and after["can_change_form"] is False and after["choices"] is None
    assert re.fullmatch(r"\d{1,2} [A-Z][a-z]{2} \d{4}, \d{1,2}:\d{2} [AP]M", after["panel"][0]["submitted_at"])
    # The Interviews tab counts who on the panel has submitted.
    listed = next(i for i in h.client.get("/staff/interviews").json()["items"] if i["id"] == row.id)
    assert listed["feedback"] == {"form": True, "submitted": 2, "total": 3, "decision": None}

    # HR enters Marcus's feedback for him: he has no email, so it can't be emailed.
    marcus = h.client.put(url, json={"interviewer": "name:marcus lim", **complete(0, submit=False)}, headers=headers).json()["panel"][2]
    assert marcus["via"] == "hr" and marcus["entered_by"] == "Hr Example" and marcus["status"] == "draft"
    no_email = h.client.post(f"{url}/link/email", json={"interviewer": "name:marcus lim"}, headers=headers)
    assert no_email.status_code == 409 and "no email address" in no_email.json()["detail"]
    assert h.client.put(url, json={"interviewer": "someone@example.com", "revision": 0}, headers=headers).status_code == 404


def test_after_the_round_staff_see_the_panel_summary_and_record_a_decision(harness):
    h = harness
    headers = signed_in(h)
    row = interview(h)
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "both"}, headers=headers).status_code == 200
    done = h.client.put(url, json={"interviewer": "hr@example.com", **complete(0)}, headers=headers).json()
    assert done["summary"] == {"submitted": 1, "total": 3, "verdict": "Yes", "technical": 3.0, "behavioural": 4.0}
    assert done["decision"] is None and done["can_decide"] is True
    app_id = h.applications["bob"].id
    decisions = lambda: [d.outcome for d in h.db.scalars(select(ScreeningDecision).where(ScreeningDecision.application_id == app_id)
                                                         .order_by(ScreeningDecision.id))]  # noqa: E731
    before = decisions()

    # Hold is also the application's decision, so Pipeline moves the card; the reason is kept.
    held = h.client.post(f"{url}/decision", json={"decision": "hold", "remark": "Waiting on budget"}, headers=headers)
    assert held.status_code == 200, held.text
    assert held.json()["decision"]["decision"] == "hold" and held.json()["decision"]["remark"] == "Waiting on budget"
    assert held.json()["decision"]["by"] == "Hr Example" and decisions() == [*before, "hold"]
    # Another round moves them back to shortlisted; an offer after that records nothing new on the application.
    assert h.client.post(f"{url}/decision", json={"decision": "next_round"}, headers=headers).status_code == 200
    assert h.client.post(f"{url}/decision", json={"decision": "offer"}, headers=headers).json()["decision"]["decision"] == "offer"
    assert decisions() == [*before, "hold", "shortlist"]
    listed = next(i for i in h.client.get("/staff/interviews").json()["items"] if i["id"] == row.id)
    assert listed["feedback"]["decision"] == "offer" and listed["shortlisted"] is True
    assert h.client.post(f"{url}/decision", json={"decision": "reject"}, headers=headers).status_code == 200
    listed = next(i for i in h.client.get("/staff/interviews").json()["items"] if i["id"] == row.id)
    assert listed["shortlisted"] is False
    assert h.client.post(f"{url}/decision", json={"decision": "maybe"}, headers=headers).status_code == 422

    # Not before the round starts.
    later = Interview(application_id=app_id, vacancy_id=row.vacancy_id, created_by_id=h.users["hr"].id, round_name="Final interview",
        duration_seconds=3600, mode="online", interviewers=PANEL, documents=[], preparation=[], agenda=[],
        starts_at=datetime.now(UTC) + timedelta(days=1))
    h.db.add(later)
    h.db.commit()
    early = h.client.post(f"/staff/interviews/{later.id}/feedback/decision", json={"decision": "offer"}, headers=headers)
    assert early.status_code == 409 and h.client.get(f"/staff/interviews/{later.id}/feedback").json()["can_decide"] is False


def test_hr_only_views_feedback_and_hiring_managers_rate(harness):
    h = harness
    headers = signed_in(h)
    panel = [{"name": "Hr Example", "role": "HR", "email": "hr@example.com"}, PANEL[1], PANEL[2]]
    row = interview(h, panel=panel)
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "both"}, headers=headers).status_code == 200

    # HR is on the panel but cannot rate: no form of their own, no link, and nothing hidden from them.
    first = h.client.get(url).json()
    hr = first["panel"][0]
    assert first["me"] is None and hr["rates"] is False and hr["can_edit"] is False and first["summary"]["total"] == 2
    own = h.client.put(url, json={"interviewer": "hr@example.com", **complete(0)}, headers=headers)
    assert own.status_code == 409 and "only views" in own.json()["detail"]
    assert h.client.post(f"{url}/link", json={"interviewer": "hr@example.com"}, headers=headers).status_code == 409

    made = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()
    assert h.client.put("/interview-feedback", json=complete(0), headers=link_headers(made["path"])).status_code == 200
    seen = h.client.get(url).json()
    assert seen["hidden"] == 0 and seen["panel"][1]["feedback"]["recommendation"] == "yes"
    assert seen["summary"]["submitted"] == 1 and seen["summary"]["total"] == 2
    listed = next(i for i in h.client.get("/staff/interviews").json()["items"] if i["id"] == row.id)["feedback"]
    assert listed == {"form": True, "submitted": 1, "total": 2, "decision": None}

    # An older interview where HR had already submitted keeps that feedback counted.
    h.db.add(InterviewFeedback(interview_id=row.id, interviewer_key="hr@example.com", interviewer_name="Hr Example",
                               interviewer_role="HR", interviewer_email="hr@example.com", answers={}, recommendation="yes",
                               status="submitted", revision=1, via="self", submitted_at=datetime.now(UTC)))
    h.db.commit()
    kept = h.client.get(url).json()
    assert kept["panel"][0]["rates"] is True and kept["summary"]["submitted"] == 2 and kept["summary"]["total"] == 3

    # The role decides; an interviewer saved with the old per-interviewer flag is accepted and the flag dropped.
    assert service.gives_feedback("HR") is False and service.gives_feedback(" hiring manager ") and service.gives_feedback("")
    assert Interviewer(name="Aina", role="HR", rates=True).model_dump(mode="json") == {"name": "Aina", "role": "HR", "email": None}


def save_bank(h, headers, revision, questions):
    saved = h.client.put(f"/staff/vacancies/{h.vacancies[0].id}/interview-questions", headers=headers,
                         json={"level": "", "revision": revision, "questions": questions})
    assert saved.status_code == 200, saved.text


def keys(form):
    return [item["key"] for item in form["items"]]


def test_upcoming_forms_follow_the_question_bank_and_held_ones_keep_what_was_asked(harness):
    h = harness
    headers = signed_in(h)
    row = interview(h, starts=datetime.now(UTC) + timedelta(days=1))
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "technical"}, headers=headers).status_code == 200
    link = link_headers(h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()["path"])

    # Upcoming: a rewrite reaches the form, for staff and through the link.
    edited = {**QUESTIONS[0], "question": "How would you automate leave requests end to end?"}
    fresh = {**QUESTIONS[1], "key": "qe7f8a9b", "question": "When would you queue a webhook?"}
    save_bank(h, headers, 1, [edited, fresh])
    form = h.client.get(url).json()["form"]
    assert keys(form) == ["tqa1b2c3d", "tqe7f8a9b"] and form["items"][0]["question"] == edited["question"] and form["outdated"] is False
    assert keys(h.client.get("/interview-feedback", headers=link).json()["form"]) == ["tqa1b2c3d", "tqe7f8a9b"]

    # Held: a rewrite after the start keeps the questions the interview started with.
    row.starts_at = datetime.now(UTC) - timedelta(minutes=5)
    h.db.commit()
    save_bank(h, headers, 2, [edited, {**QUESTIONS[1], "key": "qb1c2d3e", "question": "How would you retry a failed sync?"}])
    h.db.refresh(row)
    assert [q["key"] for q in row.question_snapshot["banks"][""]] == ["qa1b2c3d", "qe7f8a9b"]
    assert keys(h.client.get(url).json()["form"]) == ["tqa1b2c3d", "tqe7f8a9b"]
    assert keys(h.client.get("/interview-feedback", headers=link).json()["form"]) == ["tqa1b2c3d", "tqe7f8a9b"]

    # The first save fixes those questions: a page opened before a change can't submit a removed question's rating.
    stale = {"interviewer": "hr@example.com", "revision": 0, "recommendation": "yes", "submit": True,
             "answers": {"tqa1b2c3d": {"rating": 3}, "tqd4e5f6a": {"rating": 2}}}
    refused = h.client.put(url, json=stale, headers=headers)
    assert refused.status_code == 409 and "updated since you opened" in refused.json()["detail"]
    sent = h.client.put(url, json={**stale, "answers": {"tqa1b2c3d": {"rating": 3}, "tqe7f8a9b": {"skipped": True}}}, headers=headers)
    assert sent.status_code == 200, sent.text
    assert keys(sent.json()["form"]) == ["tqa1b2c3d", "tqe7f8a9b"] and sent.json()["panel"][0]["status"] == "submitted"

    save_bank(h, headers, 3, [edited])
    after = h.client.get(url).json()["form"]
    assert keys(after) == ["tqa1b2c3d", "tqe7f8a9b"] and after["outdated"] is False


def test_an_interview_held_before_snapshots_keeps_the_form_it_was_given(harness):
    h = harness
    headers = signed_in(h)
    row = interview(h)
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "technical"}, headers=headers).status_code == 200
    # What the migration marks on interviews that had already started.
    row.question_snapshot = {"unknown": True, "at": datetime.now(UTC).isoformat()}
    h.db.commit()
    save_bank(h, headers, 1, [{**QUESTIONS[1], "key": "qe7f8a9b", "question": "When would you queue a webhook?"}])
    assert keys(h.client.get(url).json()["form"]) == ["tqa1b2c3d", "tqd4e5f6a"]


def test_links_open_at_the_interview_time_and_stop_when_replaced_revoked_expired_or_cancelled(harness):
    h = harness
    headers = signed_in(h)
    row = interview(h, starts=datetime.now(UTC) + timedelta(days=1), round_name="Culture chat")
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).status_code == 409
    assert h.client.get(url).json()["choices"]["suggested"] == "hr"
    assert h.client.put(f"{url}/form", json={"kind": "hr"}, headers=headers).status_code == 200

    first = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()["path"]
    early = h.client.get("/interview-feedback", headers=link_headers(first)).json()
    assert early["open"] is False and early["can_edit"] is False and [i["key"] for i in early["form"]["items"]] == ["hc0ffee12"]
    refused = h.client.put("/interview-feedback", json={"revision": 0}, headers=link_headers(first))
    assert refused.status_code == 409 and refused.json()["detail"].startswith("Feedback opens when the interview starts")

    second = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()["path"]
    replaced = h.client.get("/interview-feedback", headers=link_headers(first))
    assert replaced.status_code == 404 and "replaced" in replaced.json()["detail"]
    assert h.client.get("/interview-feedback", headers=link_headers(second)).status_code == 200
    revoked = h.client.post(f"{url}/link/revoke", json={"interviewer": "aisyah@example.com"}, headers=headers).json()
    assert revoked["panel"][1]["link"]["state"] == "revoked"
    assert h.client.get("/interview-feedback", headers=link_headers(second)).status_code == 410

    third = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()["path"]
    fb = h.db.query(InterviewFeedback).filter_by(interviewer_key="aisyah@example.com").one()
    fb.link_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    h.db.commit()
    expired = h.client.get("/interview-feedback", headers=link_headers(third))
    assert expired.status_code == 410 and "expired" in expired.json()["detail"]

    fourth = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()["path"]
    row.status = "cancelled"
    h.db.commit()
    assert h.client.get("/interview-feedback", headers=link_headers(fourth)).status_code == 410
    assert h.client.get("/interview-feedback", headers={"X-Feedback-Link": "x" * 43}).status_code == 404
    assert h.client.get("/interview-feedback", headers={"X-Feedback-Link": "short"}).status_code == 422


def test_admins_set_how_long_new_links_last_and_links_already_sent_keep_their_date(harness):
    h = harness
    assert h.login(who="manager").status_code == 200
    manager = {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}
    assert h.client.get("/admin/feedback-links").status_code == 403
    assert h.client.put("/admin/feedback-links", json={"days": 3}, headers=manager).status_code == 403

    headers = signed_in(h)
    built_in = h.client.get("/admin/feedback-links").json()
    assert built_in["days"] == 14 and built_in["built_in"] is True and (built_in["min"], built_in["max"]) == (1, 90)
    row = interview(h)
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "hr"}, headers=headers).status_code == 200
    assert h.client.get(url).json()["link_days"] == 14
    h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers)
    sent = h.db.query(InterviewFeedback).filter_by(interviewer_key="aisyah@example.com").one().link_expires_at

    for days in (0, 91, "7", 7.5, None):
        assert h.client.put("/admin/feedback-links", json={"days": days}, headers=headers).status_code == 422
    saved = h.client.put("/admin/feedback-links", json={"days": 3}, headers=headers).json()
    assert saved["days"] == 3 and saved["built_in"] is False and saved["changed_by"]
    assert h.client.get(url).json()["link_days"] == 3
    h.db.expire_all()
    assert h.db.query(InterviewFeedback).filter_by(interviewer_key="aisyah@example.com").one().link_expires_at == sent

    assert h.client.post(f"{url}/link", json={"interviewer": "name:marcus lim"}, headers=headers).status_code == 200
    marcus = h.db.query(InterviewFeedback).filter(InterviewFeedback.interviewer_key != "aisyah@example.com").one()
    left = service._aware(marcus.link_expires_at) - datetime.now(UTC)
    assert timedelta(days=2, hours=23) < left <= timedelta(days=3)


def test_a_link_is_emailed_from_the_users_gmail_and_a_failed_send_changes_nothing(harness, monkeypatch):
    h = harness
    headers = signed_in(h)
    row = interview(h)
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "technical"}, headers=headers).status_code == 200
    kept = h.client.post(f"{url}/link", json={"interviewer": "aisyah@example.com"}, headers=headers).json()["path"]
    monkeypatch.setattr(interviews, "_google", lambda db, auth, scope: ("token", SimpleNamespace(google_email="hr@example.com")))

    def fail(token, raw):
        raise google.GoogleError(502, "Gmail is unavailable.")
    monkeypatch.setattr(google, "send_message", fail)
    failed = h.client.post(f"{url}/link/email", json={"interviewer": "aisyah@example.com"}, headers=headers)
    assert failed.status_code == 502
    assert h.client.get("/interview-feedback", headers=link_headers(kept)).status_code == 200

    sent = []
    monkeypatch.setattr(google, "send_message", lambda token, raw: sent.append(raw) or "message-id")
    emailed = h.client.post(f"{url}/link/email", json={"interviewer": "aisyah@example.com"}, headers=headers)
    assert emailed.status_code == 200, emailed.text
    assert emailed.json()["sent_to"] == "aisyah@example.com" and emailed.json()["feedback"]["panel"][1]["link"]["emailed"]
    message = message_from_bytes(sent[0], policy=policy.default)
    text = message.get_body(("plain",)).get_content()
    assert message["To"] == "Nur Aisyah <aisyah@example.com>" and message["Subject"].startswith("Interview feedback: ")
    path = text.split(f"{ORIGIN}/feedback/", 1)[1].split()[0]
    assert h.client.get("/interview-feedback", headers={"X-Feedback-Link": path}).status_code == 200
    assert h.client.get("/interview-feedback", headers=link_headers(kept)).status_code == 404
    assert "<a href=" in message.get_body(("html",)).get_content()


def test_the_dashboard_counts_the_funnel_and_lists_the_next_weeks_interviews(harness):
    h = harness
    signed_in(h)
    held = interview(h)
    later = Interview(application_id=held.application_id, vacancy_id=held.vacancy_id, created_by_id=held.created_by_id,
        round_name="Final interview", duration_seconds=2700, mode="online", meeting_link="https://meet.google.com/abc-defg-hij",
        interviewers=PANEL[:1], documents=[], preparation=[], agenda=[], starts_at=datetime.now(UTC) + timedelta(days=1))
    gone = Interview(application_id=held.application_id, vacancy_id=held.vacancy_id, created_by_id=held.created_by_id,
        round_name="Old", duration_seconds=1800, mode="online", interviewers=[], documents=[], preparation=[], agenda=[],
        starts_at=datetime.now(UTC) + timedelta(hours=2), status="cancelled")
    h.db.add_all([later, gone])
    h.vacancies[0].status = "approved"
    h.db.commit()
    metric = h.client.get(f"/staff/dashboard/metrics?vacancy_id={held.vacancy_id}").json()
    counts = {step["key"]: step["count"] for step in metric["funnel"]}
    assert counts["applications"] >= 1 and counts["shortlisted"] >= 1
    assert counts["scheduled"] == 1 and counts["held"] == 1 and counts["feedback"] == 0
    assert [item["id"] for item in metric["upcoming"]] == [later.id]
    assert metric["upcoming"][0]["round_name"] == "Final interview" and metric["upcoming"][0]["candidate_name"]
