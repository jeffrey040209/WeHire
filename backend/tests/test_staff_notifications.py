"""New-application bell: assigned vacancies only, candidate applications only, per-staff read marker."""
from datetime import UTC, datetime, timedelta

from test_auth import ORIGIN, harness  # noqa: F401
from test_interview_feedback import PANEL, interview
from app.models import Application, Interview, InterviewFeedback, VacancyLifecycle


def headers(h):
    return {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}


def test_feed_is_staff_only_and_scoped_to_assigned_vacancies(harness):
    h = harness
    assert h.client.get("/staff/notifications").status_code == 401
    h.login("bob"); assert h.client.get("/staff/notifications").status_code == 403
    h.login("hr")
    data = h.client.get("/staff/notifications").json()
    # hr is assigned to vacancy 0 only: bob's and carol's applications there, not carol's on vacancy 1.
    assert {item["application_id"] for item in data["items"]} == {h.applications["bob"].id, h.applications["carol_same_vacancy"].id}
    assert data["unread"] == 2 and all(item["new"] for item in data["items"])
    assert data["items"][0]["vacancy_title"] == "Backend developer" and data["items"][0]["candidate"] == "Carol Example"


def test_mark_seen_clears_badge_until_a_new_application_arrives(harness):
    h = harness
    h.login("hr")
    newest = h.client.get("/staff/notifications").json()["items"][0]["application_id"]
    assert h.client.post("/staff/notifications/seen", json={"last_id": newest}).status_code == 403  # CSRF required
    assert h.client.post("/staff/notifications/seen", json={"last_id": newest}, headers=headers(h)).json() == {"unread": 0}
    assert not any(item["new"] for item in h.client.get("/staff/notifications").json()["items"])
    h.db.add(Application(candidate_user_id=h.users["carol"].id, vacancy_id=h.vacancies[0].id)); h.db.commit()
    data = h.client.get("/staff/notifications").json()
    assert data["unread"] == 1 and data["items"][0]["new"]


def test_archived_vacancies_and_staff_uploads_do_not_notify(harness):
    h = harness
    h.db.add(Application(candidate_user_id=None, external_name="Uploaded CV", vacancy_id=h.vacancies[0].id))
    h.db.add(VacancyLifecycle(vacancy_id=h.vacancies[0].id, status="archived")); h.db.commit()
    h.login("hr")
    assert h.client.get("/staff/notifications").json() == {"unread": 0, "items": [], "muted": []}


def test_interview_reminders_and_feedback_name_their_interview(harness):
    """So the bell can open the interview itself: its card for a reminder, its feedback page for new feedback."""
    h = harness
    h.login("hr")
    soon = interview(h, starts=datetime.now(UTC) + timedelta(hours=2))
    held = Interview(application_id=soon.application_id, vacancy_id=soon.vacancy_id, created_by_id=h.users["hr"].id, round_name="First interview",
        duration_seconds=3600, mode="online", interviewers=PANEL, documents=[], preparation=[], agenda=[], starts_at=datetime.now(UTC) - timedelta(days=1))
    h.db.add(held)
    h.db.flush()
    h.db.add(InterviewFeedback(interview_id=held.id, interviewer_key="aisyah@example.com", interviewer_name="Nur Aisyah", answers={},
                               status="submitted", submitted_at=datetime.now(UTC)))
    h.db.commit()
    items = {item["kind"]: item for item in h.client.get("/staff/notifications").json()["items"] if item["kind"] != "application"}
    assert items["interview"]["interview_id"] == soon.id
    assert items["feedback"]["interview_id"] == held.id
