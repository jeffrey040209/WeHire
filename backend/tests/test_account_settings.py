"""Settings: profile details, photo, password, signed-in devices, notification choices, data download and closing."""
from datetime import timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from test_auth import ORIGIN, PASSWORD, harness  # noqa: F401
from app.core.security import now
from app.main import app
from app.models import AccountPhoto, AuthSession, Interview, InterviewFeedback, ScreeningDecision
from app.services import account

CHROME_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"


def headers(client):
    return {"Origin": ORIGIN, "X-CSRF-Token": client.get("/auth/csrf").json()["csrf_token"]}


def image(fmt="PNG", size=(600, 400)):
    out = BytesIO()
    Image.new("RGB", size, (120, 80, 200)).save(out, fmt)
    return out.getvalue()


def second_device(who, agent=SAFARI_IPHONE):
    client = TestClient(app)
    response = client.post("/auth/login", json={"email": f"{who}@example.com", "password": PASSWORD},
                           headers={"Origin": ORIGIN, "User-Agent": agent})
    assert response.status_code == 200
    return client


def test_device_names_from_user_agents():
    assert account.device(CHROME_MAC) == "Chrome on macOS"
    assert account.device(SAFARI_IPHONE) == "Safari on iPhone"
    assert account.device("Mozilla/5.0 (Windows NT 10.0) Chrome/131.0 Safari/537.36 Edg/131.0") == "Edge on Windows"
    assert account.device("") == "Unknown device" and account.device(None) == "Unknown device"


def test_staff_profile_keeps_work_details_and_candidates_still_need_a_phone(harness):
    h = harness
    h.login("hr")
    saved = h.client.put("/auth/profile", headers=headers(h.client), json={
        "first_name": " Hana ", "last_name": "Example", "phone": "", "job_title": " Talent   lead ", "department": "People"}).json()
    assert (saved["name"], saved["phone"], saved["job_title"], saved["department"]) == ("Hana Example", None, "Talent lead", "People")
    assert h.client.get("/auth/me").json()["job_title"] == "Talent lead"
    assert h.client.put("/auth/profile", headers=headers(h.client), json={
        "first_name": "Hana", "last_name": "Example", "job_title": "<b>"}).status_code == 422
    h.login("bob")
    missing = h.client.put("/auth/profile", headers=headers(h.client), json={"first_name": "Bob", "last_name": "Example"})
    assert missing.status_code == 422
    kept = h.client.put("/auth/profile", headers=headers(h.client), json={
        "first_name": "Bob", "last_name": "Example", "phone": "0120000000", "job_title": "Ignored"}).json()
    assert kept["phone"] == "+60 12-000 0000" and kept["job_title"] is None


def test_photo_is_squared_replaced_removed_and_uploaded_again(harness):
    h = harness
    h.login("hr")
    assert h.client.get("/auth/photo").status_code == 404 and h.client.get("/auth/me").json()["photo"] is None
    put = lambda data, name="me.png": h.client.put("/auth/photo", headers=headers(h.client), files={"file": (name, data)})
    assert put(image()).status_code == 200
    stored = Image.open(BytesIO(h.client.get("/auth/photo").content))
    assert (stored.format, stored.size) == ("JPEG", (account.PHOTO_SIZE, account.PHOTO_SIZE))
    assert h.client.get("/auth/me").json()["photo"] is not None
    assert put(b"not an image", "me.jpg").status_code == 415
    assert put(image("GIF"), "me.gif").status_code == 415
    assert h.client.delete("/auth/photo", headers=headers(h.client)).json() == {"photo": None}
    assert h.client.get("/auth/photo").status_code == 404
    assert put(image("JPEG")).status_code == 200 and h.client.get("/auth/photo").status_code == 200
    rows = h.db.scalars(select(AccountPhoto).execution_options(include_deleted=True)).all()
    assert len(rows) == 1 and rows[0].deleted_at is None


def test_changing_password_needs_the_current_one_and_signs_out_other_devices(harness):
    h = harness
    h.login("hr")
    other = second_device("hr")
    wrong = h.client.post("/auth/password", headers=headers(h.client), json={"current_password": "nope", "password": "brand-new-pass"})
    assert wrong.status_code == 400 and "current password" in wrong.json()["detail"]
    done = h.client.post("/auth/password", headers=headers(h.client), json={"current_password": PASSWORD, "password": "brand-new-pass"})
    assert done.json() == {"signed_out": 1}
    assert h.client.get("/auth/me").status_code == 200 and other.get("/auth/me").status_code == 401
    assert h.login("hr").status_code == 401 and h.login("hr", password="brand-new-pass").status_code == 200


def test_signed_in_devices_can_be_listed_and_signed_out(harness):
    h = harness
    h.client.post("/auth/login", json={"email": "hr@example.com", "password": PASSWORD}, headers={"Origin": ORIGIN, "User-Agent": CHROME_MAC})
    phone, tablet = second_device("hr"), second_device("hr", "Mozilla/5.0 (Linux; Android 14) Chrome/131.0 Mobile Safari/537.36")
    items = h.client.get("/auth/sessions").json()["items"]
    assert items[0] == {**items[0], "current": True, "device": "Chrome on macOS"} and len(items) == 3
    phone_id = next(item["id"] for item in items if item["device"] == "Safari on iPhone")
    assert h.client.delete(f"/auth/sessions/{items[0]['id']}", headers=headers(h.client)).status_code == 400
    assert h.client.delete(f"/auth/sessions/{phone_id}", headers=headers(h.client)).status_code == 204
    assert phone.get("/auth/me").status_code == 401 and tablet.get("/auth/me").status_code == 200
    assert h.client.delete(f"/auth/sessions/{phone_id}", headers=headers(h.client)).status_code == 404
    assert h.client.post("/auth/sessions/sign-out-others", headers=headers(h.client)).json() == {"signed_out": 1}
    assert tablet.get("/auth/me").status_code == 401 and len(h.client.get("/auth/sessions").json()["items"]) == 1
    # Someone else's session cannot be ended from this account.
    bob = second_device("bob")
    bob_session = h.db.scalar(select(AuthSession).where(AuthSession.user_id == h.users["bob"].id, AuthSession.revoked_at.is_(None)))
    assert h.client.delete(f"/auth/sessions/{bob_session.id}", headers=headers(h.client)).status_code == 404
    assert bob.get("/auth/me").status_code == 200


def test_candidates_download_their_data_without_staff_assessments(harness):
    h = harness
    h.login("hr")
    assert h.client.get("/auth/export").status_code == 403
    h.login("bob")
    response = h.client.get("/auth/export")
    assert response.headers["content-disposition"].startswith("attachment")
    data = response.json()
    assert data["account"]["email"] == "bob@example.com" and data["account"]["first_name"] == "Bob"
    assert set(data) == {"exported_at", "account", "applications"}


def test_closing_a_candidate_account_removes_details_and_blocks_sign_in(harness):
    h = harness
    h.login("hr")
    assert h.client.post("/auth/close", headers=headers(h.client), json={"password": PASSWORD}).status_code == 403
    h.login("bob")
    other = second_device("bob")
    h.client.put("/auth/photo", headers=headers(h.client), files={"file": ("me.png", image())})
    assert h.client.post("/auth/close", headers=headers(h.client), json={"password": "wrong"}).status_code == 400
    assert h.client.post("/auth/close", headers=headers(h.client), json={"password": PASSWORD}).status_code == 204
    assert h.client.get("/auth/me").status_code == 401 and other.get("/auth/me").status_code == 401
    assert h.login("bob").status_code == 401
    h.db.expire_all()
    bob = h.users["bob"]
    h.db.refresh(bob)
    assert bob.email == f"closed-{bob.id}@{account.CLOSED_DOMAIN}" and not bob.is_active
    assert (bob.first_name, bob.last_name, bob.phone) == (None, None, None)
    assert account.photo(h.db, bob.id) is None
    # The application stays with the company.
    assert h.applications["bob"].candidate_user_id == bob.id


def _interview(h, starts_in, interviewers, created_by="manager"):
    row = Interview(application_id=h.applications["bob"].id, vacancy_id=h.vacancies[0].id, created_by_id=h.users[created_by].id,
                    round_name="First", duration_seconds=2700, mode="online", interviewers=interviewers, documents=[],
                    preparation=[], agenda=[], starts_at=now() + starts_in)
    h.db.add(row); h.db.flush()
    return row


def test_bell_shows_decisions_feedback_and_reminders_from_others(harness):
    h = harness
    h.login("hr")
    bob_app = h.applications["bob"]
    h.db.add(ScreeningDecision(application_id=bob_app.id, actor_id=h.users["manager"].id, outcome="shortlist",
                               idempotency_key="a", request_data={}))
    h.db.add(ScreeningDecision(application_id=bob_app.id, actor_id=h.users["hr"].id, outcome="hold",
                               idempotency_key="b", request_data={}))
    soon = _interview(h, timedelta(hours=3), [{"name": "Hr Example", "email": "hr@example.com"}])
    _interview(h, timedelta(hours=2), [{"name": "Someone", "email": "someone@example.com"}])   # not on this panel
    _interview(h, timedelta(days=3), [{"name": "Hr Example", "email": "hr@example.com"}])     # not within a day
    h.db.add(InterviewFeedback(interview_id=soon.id, interviewer_key="m@example.com", interviewer_name="Mia Panel",
                               answers={}, status="submitted", submitted_at=now()))
    h.db.commit()
    data = h.client.get("/staff/notifications").json()
    kinds = sorted(item["kind"] for item in data["items"])
    assert kinds == ["application", "application", "decision", "feedback", "interview"]
    decision = next(item for item in data["items"] if item["kind"] == "decision")
    assert decision["text"] == "Manager Example shortlisted them for Backend developer" and decision["candidate"] == "Bob Example"
    assert data["unread"] == 5
    newest_other = max(item["created_at"] for item in data["items"] if item["kind"] != "application")
    newest_app = max(item["application_id"] for item in data["items"] if item["kind"] == "application")
    seen = h.client.post("/staff/notifications/seen", headers=headers(h.client), json={"last_id": newest_app, "seen_at": newest_other})
    assert seen.json() == {"unread": 0}


def test_muted_kinds_leave_the_bell_and_can_be_turned_back_on(harness):
    h = harness
    h.login("manager")
    assert h.client.get("/staff/notifications/preferences").json() == {"muted": []}
    h.login("hr")
    assert h.client.put("/staff/notifications/preferences", headers=headers(h.client), json={"muted": ["nope"]}).status_code == 422
    saved = h.client.put("/staff/notifications/preferences", headers=headers(h.client), json={"muted": ["decision", "application"]})
    assert saved.json() == {"muted": ["application", "decision"]}
    data = h.client.get("/staff/notifications").json()
    assert data == {"unread": 0, "items": [], "muted": ["application", "decision"]}
    h.client.put("/staff/notifications/preferences", headers=headers(h.client), json={"muted": []})
    assert len(h.client.get("/staff/notifications").json()["items"]) == 2
    h.login("bob")
    assert h.client.get("/staff/notifications/preferences").status_code == 403
