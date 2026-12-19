"""Candidate contact profile: required at sign-up, editable by its owner, needed before applying."""
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from test_auth import harness, ORIGIN, PASSWORD  # noqa: F401
from app.models import User
from app.schemas.profile import ProfileInput, clean_phone

PROFILE = {"first_name": "  Mira   Demo ", "last_name": "binti Example", "phone": "+60 12-000 0000"}


def test_profile_validation():
    data = ProfileInput(**PROFILE)
    assert data.first_name == "Mira Demo" and data.last_name == "binti Example"
    for phone in ("012-0000000", "(03) 0000 0000", "+6500000000"):
        assert clean_phone(phone)
    for bad in ({"first_name": ""}, {"last_name": "R2D2"}, {"first_name": "name@example.com"}, {"phone": "12345"},
                {"phone": "call me"}, {"phone": "+60 12 345 678 901 234 5"}):
        with pytest.raises(ValidationError):
            ProfileInput(**{**PROFILE, **bad})
    with pytest.raises(ValidationError):
        ProfileInput(**PROFILE, role="hr")


def test_registration_requires_profile_and_stores_it(harness):
    h = harness
    body = {"email": "aisyah@example.com", "password": PASSWORD}
    assert h.client.post("/auth/register", headers={"Origin": ORIGIN}, json=body).status_code == 422
    assert h.client.post("/auth/register", headers={"Origin": ORIGIN}, json={**body, **PROFILE}).status_code == 202
    user = h.db.scalar(select(User).where(User.email == "aisyah@example.com"))
    assert (user.first_name, user.last_name, user.phone) == ("Mira Demo", "binti Example", "+60 12-000 0000")


def test_owner_updates_profile_and_me_reports_completeness(harness):
    h = harness
    bob = h.users["bob"]
    bob.first_name = bob.last_name = bob.phone = None
    h.db.commit()
    h.login("bob")
    me = h.client.get("/auth/me").json()
    assert me["profile_complete"] is False and me["name"] is None
    token = h.client.get("/auth/csrf").json()["csrf_token"]
    head = {"Origin": ORIGIN, "X-CSRF-Token": token}
    assert h.client.put("/auth/profile", headers={"Origin": ORIGIN}, json=PROFILE).status_code == 403
    assert h.client.put("/auth/profile", headers=head, json={**PROFILE, "phone": "abc"}).status_code == 422
    saved = h.client.put("/auth/profile", headers=head, json=PROFILE)
    assert saved.status_code == 200, saved.text
    assert saved.json()["name"] == "Mira Demo binti Example" and saved.json()["profile_complete"] is True
    h.db.refresh(bob)
    assert bob.phone == "+60 12-000 0000"
    # Staff accounts are never blocked by a missing profile.
    h.login("hr")
    assert h.client.get("/auth/me").json()["profile_complete"] is True


def test_new_application_needs_a_complete_profile(monkeypatch):
    from types import SimpleNamespace
    from app.services import candidate_vacancies as service
    monkeypatch.setattr(service.store, "lock_vacancy", lambda db, i: object())
    monkeypatch.setattr(service.store, "open_for_applications", lambda db, i: SimpleNamespace(id=1))
    monkeypatch.setattr(service.store, "application", lambda db, u, v: None)
    auth = SimpleNamespace(user=SimpleNamespace(id=5, first_name="Mira", last_name=None, phone="+60120000000"))
    with pytest.raises(service.CandidateVacancyError) as error:
        service.apply(None, auth, 3)
    assert error.value.status == 409 and "contact number" in error.value.detail


def test_malaysian_numbers_share_one_format():
    from app.schemas.profile import clean_phone
    for typed in ("01100000000", "011-0000 0000", "+60110000 0000", "60110000 0000", "(+60) 11 0000-0000", "+60 11-00000000"):
        assert clean_phone(typed) == "+60 11-0000 0000"
    assert clean_phone("012 0000000") == clean_phone("+0120000000") == "+60 12-000 0000"
    assert clean_phone("(03) 0000 0000") == "+60 3-0000 0000"
    assert clean_phone("07-000 0000") == "+60 7-000 0000"
    assert clean_phone("082 000000") == "+60 82-000 000"
    # Foreign and unrecognised numbers keep the shape they were typed in.
    assert clean_phone("+65 0000 0000") == "+65 0000 0000"
    assert clean_phone("1800 00 0000") == "1800 00 0000"
