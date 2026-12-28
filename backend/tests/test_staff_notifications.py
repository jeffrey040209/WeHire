"""New-application bell: assigned vacancies only, candidate applications only, per-staff read marker."""
from test_auth import ORIGIN, harness  # noqa: F401
from app.models import Application, VacancyLifecycle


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
