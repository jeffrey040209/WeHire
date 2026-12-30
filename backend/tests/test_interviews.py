"""Interview email format, scheduling input, interview states and the Google Workspace client (no network)."""
import base64
import json
import time
from datetime import UTC, date, datetime, timedelta
from email import message_from_bytes
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.models.interview import Interview
from app.models.review import ScreeningDecision
from app.schemas.interview import InterviewInput
from app.services import google_workspace as google, interview_email as mail, interviews
from test_auth import harness  # noqa: F401
from test_interview_feedback import interview, signed_in

START = datetime(2026, 5, 18, 8, 0, tzinfo=UTC)  # 04:00 PM in Kuala Lumpur


def invite(**changes):
    values = dict(kind="invite", interview_id=7, sequence=0, candidate_name="Lee Chen Zhun", candidate_email="lee@example.com",
        role="Backend Developer", round_name="First interview", starts_at=START, duration_seconds=3600, mode="online",
        meeting_link="https://meet.google.com/abc-defg-hij", location=None,
        interviewers=[{"name": "Denny", "role": "Hiring Manager"}, {"name": "Aly", "role": "HR"}],
        documents=list(mail.DEFAULT_DOCUMENTS), documents_due=date(2026, 5, 15), documents_received=False,
        additional_info=mail.DEFAULT_ADDITIONAL_INFO, preparation=list(mail.DEFAULT_PREPARATION), agenda=list(mail.DEFAULT_AGENDA),
        signature={"name": "Aly", "title": "Human Resources Executive", "phone": "+6011 0000 0000"})
    return mail.Invite(**{**values, **changes})


def test_invite_follows_the_company_format():
    body = mail.text(invite())
    assert body.startswith("Hi Lee Chen Zhun,\n\nCongratulations on advancing to the next stage")
    assert "Documents Required:\n- Photocopy of Identity Card (IC) or Passport" in body
    assert "Please submit these documents by 15/05/2026." in body
    assert "Interview Date & Time: Monday (May 18, 2026) 04:00 PM" in body
    assert "  1. Denny - Hiring Manager\n  2. Aly - HR" in body
    assert body.endswith("Warmest Regards,\nAly\nHuman Resources Executive\n+6011 0000 0000")
    page = mail.html(invite())
    assert "<b>Documents Required:</b>" in page and "Interview Details:" in page
    assert '<a href="https://meet.google.com/abc-defg-hij"' in page
    assert '+6011 0000 0000</p><p style="margin:12px 0 0"><img src="data:image/png;base64,' in page
    assert mail.subject(invite(company="Example Sdn Bhd")) == "First Interview Invitation – Backend Developer at Example Sdn Bhd"
    assert mail.subject(invite(round_name="technical interview")) == "Technical Interview Invitation – Backend Developer"
    assert mail.subject(invite(round_name="HR round", kind="cancel")) == "Interview Cancelled (HR Round) – Backend Developer"


def test_documents_are_left_out_once_received_or_not_needed():
    for changes in ({"documents_received": True}, {"documents": []}):
        body = mail.text(invite(**changes))
        assert "Documents Required" not in body and "Once we've received" not in body
        assert "Your interview has been scheduled as follows:" in body


def test_reschedule_and_cancel_wording():
    moved = mail.text(invite(kind="reschedule"))
    assert "has been rescheduled" in moved and "The updated interview details are as follows:" in moved
    assert mail.subject(invite(kind="reschedule")) == "Updated First Interview Schedule – Backend Developer"
    cancelled = invite(kind="cancel")
    assert "has been cancelled" in mail.text(cancelled) and "Interview Details" not in mail.html(cancelled)
    parts = [p.get_content_type() for p in message_from_bytes(mail.mime(cancelled)).walk()]
    assert "text/calendar" not in parts


def test_in_person_shows_the_location():
    body = mail.text(invite(mode="in_person", meeting_link=None, location="Level 5, Menara Example, Kuala Lumpur"))
    assert "Interview Type: In-person Interview Session" in body
    assert "Interview Location: Level 5, Menara Example, Kuala Lumpur" in body and "Interview Link" not in body


def test_typed_values_are_escaped():
    page = mail.html(invite(candidate_name="<script>x</script>", meeting_link="javascript:alert(1)",
        interviewers=[{"name": "A & B", "role": "<b>HR</b>"}]))
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert 'href="javascript' not in page
    assert "A &amp; B - &lt;b&gt;HR&lt;/b&gt;" in page


@pytest.mark.parametrize("kind", ["invite", "reschedule", "cancel"])
def test_mime_has_inline_logo_and_calendar_file_when_scheduled(kind):
    message = message_from_bytes(mail.mime(invite(kind=kind)))
    assert message["To"] == "Lee Chen Zhun <lee@example.com>"
    parts = {part.get_content_type(): part for part in message.walk()}
    assert "text/plain" in parts
    assert ("text/calendar" in parts) == (kind != "cancel")
    html_part, logo = parts["multipart/related"].get_payload()
    assert html_part.get_content_type() == "text/html"
    assert logo.get_content_type() == "image/png"
    assert logo.get_content_disposition() == "inline"
    assert logo.get_payload(decode=True) == mail.LOGO_PATH.read_bytes()
    assert logo.get_payload(decode=True).startswith(b"\x89PNG\r\n\x1a\n")
    page = html_part.get_payload(decode=True).decode(html_part.get_content_charset())
    cid = logo["Content-ID"][1:-1]
    assert '+6011 0000 0000</p><p style="margin:12px 0 0"><img src="cid:' + cid + '"' in page


def test_calendar_file_folds_long_lines_and_escapes_text():
    data = mail.ics(invite(round_name="Final; interview, round 2"), now=START).decode()
    assert "\r\n" in data and all(len(line.encode()) <= 75 for line in data.split("\r\n"))
    unfolded = data.replace("\r\n ", "")
    assert "SUMMARY:Final\\; interview\\, round 2 – Backend Developer" in unfolded
    assert "DTSTART:20260518T080000Z" in unfolded and "DTEND:20260518T090000Z" in unfolded
    assert "UID:interview-7@wehire" in unfolded and "SEQUENCE:0" in unfolded


def test_compose_url_carries_the_plain_text():
    url = mail.compose_url(invite())
    assert url.startswith("https://mail.google.com/mail/?view=cm&fs=1&to=lee%40example.com&su=First%20Interview%20Invitation")
    assert "Documents%20Required" in url


def payload(**changes):
    return {"round_name": "First interview", "starts_at": "2027-01-05T10:00", "mode": "online", "meeting_link": "meet.google.com/abc-defg-hij",
        "interviewers": [{"name": "Denny", "role": "Hiring Manager"}], "documents": ["IC", " ", ""], "documents_due": "2027-01-03",
        "signature": {"name": "Aly"}, **changes}


def test_scheduling_input_is_cleaned():
    data = InterviewInput.model_validate(payload())
    assert data.meeting_link == "https://meet.google.com/abc-defg-hij" and data.documents == ["IC"]
    assert InterviewInput.model_validate(payload(documents=[])).documents_due is None
    assert InterviewInput.model_validate(payload(meeting_link="", calendar=True)).meeting_link == ""
    with pytest.raises(ValidationError, match="meeting link"):
        InterviewInput.model_validate(payload(meeting_link=""))
    with pytest.raises(ValidationError, match="location"):
        InterviewInput.model_validate(payload(mode="in_person"))
    with pytest.raises(ValidationError):
        InterviewInput.model_validate(payload(meeting_link="http://insecure.example.com"))
    for bad in ("https://example", "example", "https://meet google.com/x"):
        with pytest.raises(ValidationError, match="Check the meeting link"):
            InterviewInput.model_validate(payload(meeting_link=bad))
    with pytest.raises(ValidationError):
        InterviewInput.model_validate(payload(interviewers=[]))


def test_short_duration_can_be_scheduled_and_ends_after_ten_seconds(harness, monkeypatch):
    h = harness
    headers = signed_in(h)
    application = h.applications["bob"]
    h.db.add(ScreeningDecision(
        application_id=application.id, actor_id=h.users["hr"].id, outcome="shortlist",
        idempotency_key="duration-test", request_data={},
    ))
    h.db.commit()
    now = START - timedelta(minutes=1)
    monkeypatch.setattr(interviews, "_now", lambda: now)

    url = f"/staff/applications/{application.id}/interviews"
    request = payload(
        starts_at=mail.local(START).strftime("%Y-%m-%dT%H:%M"),
        duration_seconds=10, documents=[],
    )
    assert h.client.post(f"{url}/preview", json=request, headers=headers).status_code == 200
    result = h.client.post(url, json=request, headers=headers)
    assert result.status_code == 201, result.json()
    saved = result.json()["interview"]
    assert saved["duration_seconds"] == 10
    stored = h.db.get(Interview, saved["id"])
    assert stored.duration_seconds == 10
    event = interviews._event(h.db, stored, application, h.vacancies[0])
    assert datetime.fromisoformat(event["end"]["dateTime"]) == START + timedelta(seconds=10)
    assert b"DTEND:20260518T080010Z" in mail.ics(invite(duration_seconds=10), now=START)

    assert h.client.post(f"/staff/interviews/{stored.id}/sent", headers=headers).status_code == 200
    now = START + timedelta(seconds=9)
    assert h.client.get(url).json()["items"][0]["state"] == "ready"
    now = START + timedelta(seconds=10)
    assert h.client.get(url).json()["items"][0]["state"] == "held"


def test_duration_still_accepts_whole_minutes():
    assert InterviewInput.model_validate(payload()).length_seconds == 3600
    assert InterviewInput.model_validate(payload(duration_minutes=45)).length_seconds == 2700
    for seconds in (0, 11, 901, 28801):
        with pytest.raises(ValidationError, match="whole-minute duration"):
            InterviewInput.model_validate(payload(duration_seconds=seconds))
    with pytest.raises(ValidationError, match="must agree"):
        InterviewInput.model_validate(payload(duration_seconds=10, duration_minutes=30))


def row(**changes):
    values = dict(status="scheduled", pending_email=None, starts_at=datetime(2027, 1, 5, 2, 0, tzinfo=UTC), duration_seconds=3600,
        documents=["IC"], documents_received_at=None, documents_due=date(2027, 1, 3))
    return SimpleNamespace(**{**values, **changes})


def test_interview_states():
    before_due = datetime(2027, 1, 2, tzinfo=UTC)
    assert interviews.state(row(pending_email="invite"), before_due) == "draft"
    assert interviews.state(row(pending_email="reschedule"), before_due) == "update_pending"
    assert interviews.state(row(), before_due) == "documents_pending"
    assert interviews.state(row(), datetime(2027, 1, 4, tzinfo=UTC)) == "documents_overdue"
    assert interviews.state(row(documents_received_at=before_due), before_due) == "ready"
    assert interviews.state(row(documents=[]), before_due) == "ready"
    assert interviews.state(row(), datetime(2027, 1, 5, 3, 1, tzinfo=UTC)) == "held"
    assert interviews.state(row(status="cancelled", pending_email="cancel"), before_due) == "cancel_pending"
    assert interviews.state(row(status="cancelled"), before_due) == "cancelled"


def settings(**changes):
    return Settings(_env_file=None, **{"google_client_id": "client.apps.googleusercontent.com", "google_client_secret": SecretStr("client-secret"),
        "google_redirect_uri": "http://localhost:3012/api/staff/google/callback", "google_token_key": SecretStr("a-long-random-test-key"), **changes})


def test_google_needs_every_setting():
    assert settings().google_configured
    assert not Settings(_env_file=None).google_configured
    with pytest.raises(google.GoogleError) as error:
        google.make_state(Settings(_env_file=None), 1, 1, "/staff/interviews")
    assert error.value.status == 503


def test_state_is_bound_to_the_session_and_expires(monkeypatch):
    config = settings()
    state = google.make_state(config, 4, 9, "/staff/resumes?vacancy_id=3")
    assert google.read_state(config, state, 4, 9) == "/staff/resumes?vacancy_id=3"
    for user, session in ((5, 9), (4, 10)):
        with pytest.raises(google.GoogleError):
            google.read_state(config, state, user, session)
    body, _, signature = state.partition(".")
    forged = base64.urlsafe_b64encode(json.dumps({**json.loads(base64.urlsafe_b64decode(body + "==")), "u": 5}).encode()).rstrip(b"=").decode()
    with pytest.raises(google.GoogleError):
        google.read_state(config, f"{forged}.{signature}", 5, 9)
    monkeypatch.setattr(google.time, "time", lambda: time.time_ns() / 1e9 + google.STATE_SECONDS + 5)
    with pytest.raises(google.GoogleError, match="too long"):
        google.read_state(config, state, 4, 9)


def test_auth_url_asks_for_offline_access_with_pkce():
    url = httpx.URL(google.auth_url(settings(), "state-value", login_hint="aly@example.com"))
    params = dict(url.params)
    assert params["access_type"] == "offline" and params["prompt"] == "consent" and params["code_challenge_method"] == "S256"
    assert google.GMAIL_SCOPE in params["scope"] and google.CALENDAR_SCOPE in params["scope"]
    assert params["redirect_uri"] == "http://localhost:3012/api/staff/google/callback"


def test_refresh_tokens_are_encrypted():
    config = settings()
    stored = google.encrypt(config, "1//refresh-token")
    assert "refresh-token" not in stored and google.decrypt(config, stored) == "1//refresh-token"
    with pytest.raises(google.GoogleError) as error:
        google.decrypt(settings(google_token_key=SecretStr("another-key-entirely")), stored)
    assert error.value.code == "reconnect"


def id_token(claims):
    return "header." + base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode() + ".signature"


def test_exchange_reads_the_account_email():
    seen = {}

    def handler(request):
        seen.update(dict(httpx.QueryParams(request.content.decode())))
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "scope": f"openid {google.GMAIL_SCOPE}",
            "id_token": id_token({"email": "Aly@Example.com", "email_verified": True})})
    result = google.exchange(settings(), "code", "state", httpx.MockTransport(handler))
    assert result == {"email": "aly@example.com", "refresh_token": "r", "scopes": f"openid {google.GMAIL_SCOPE}"}
    assert seen["grant_type"] == "authorization_code" and len(seen["code_verifier"]) >= 43


def test_exchange_and_refresh_failures():
    without_refresh = httpx.MockTransport(lambda r: httpx.Response(200, json={"access_token": "a", "id_token": id_token({"email": "a@example.com"})}))
    with pytest.raises(google.GoogleError, match="offline"):
        google.exchange(settings(), "code", "state", without_refresh)
    with pytest.raises(google.GoogleError) as error:
        google.access_token(settings(), "r", httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_grant"})))
    assert error.value.code == "reconnect"


def test_draft_is_replaced_or_created_again():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.method == "PUT":
            return httpx.Response(404)
        return httpx.Response(200, json={"id": "r-new", "message": {"id": "m-new"}})
    assert google.save_draft("token", b"raw", "r-old", httpx.MockTransport(handler)) == ("r-new", "m-new")
    assert calls == [("PUT", "/gmail/v1/users/me/drafts/r-old"), ("POST", "/gmail/v1/users/me/drafts")]


def test_calendar_event_gets_a_meet_link():
    bodies = []

    def handler(request):
        if request.method == "POST":
            bodies.append(json.loads(request.content))
            assert request.url.params["sendUpdates"] == "all" and request.url.params["conferenceDataVersion"] == "1"
            return httpx.Response(200, json={"id": "evt1"})
        return httpx.Response(200, json={"id": "evt1", "hangoutLink": "https://meet.google.com/xyz-abcd-efg"})
    event_id, link = google.save_event("token", {"summary": "Interview"}, meet=True, request_id="req-1", transport=httpx.MockTransport(handler))
    assert (event_id, link) == ("evt1", "https://meet.google.com/xyz-abcd-efg")
    assert bodies[0]["conferenceData"]["createRequest"]["conferenceSolutionKey"] == {"type": "hangoutsMeet"}


def test_google_refusals_explain_what_to_check():
    with pytest.raises(google.GoogleError) as error:
        google.save_draft("token", b"raw", transport=httpx.MockTransport(lambda r: httpx.Response(403)))
    assert error.value.status == 403 and "Gmail API" in error.value.detail
    with pytest.raises(google.GoogleError) as error:
        google.cancel_event("token", "evt", httpx.MockTransport(lambda r: httpx.Response(401)))
    assert error.value.code == "reconnect"
    google.cancel_event("token", "evt", httpx.MockTransport(lambda r: httpx.Response(410)))  # already gone


def test_return_paths_stay_inside_wehire():
    assert interviews._safe_return("/staff/resumes?vacancy_id=3") == "/staff/resumes?vacancy_id=3"
    for bad in ("https://evil.example.com", "//evil.example.com", "/staff//evil", "/admin", None):
        assert interviews._safe_return(bad) == "/staff/interviews"
    assert interviews._with_flag("/staff/interviews", "connected") == "/staff/interviews?google=connected"
    assert interviews._with_flag("/staff/resumes?a=1", "denied") == "/staff/resumes?a=1&google=denied"


def test_times_are_shown_in_malaysia_time():
    assert mail.when(START) == "Monday (May 18, 2026) 04:00 PM"
    assert mail.local(START + timedelta(hours=10)).strftime("%H:%M") == "02:00"


def test_send_message_posts_the_raw_email():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["raw"] = json.loads(request.content)["raw"]
        return httpx.Response(200, json={"id": "sent-1", "labelIds": ["SENT"]})
    assert google.send_message("token", b"raw email", httpx.MockTransport(handler)) == "sent-1"
    assert seen["path"] == "/gmail/v1/users/me/messages/send"
    assert base64.urlsafe_b64decode(seen["raw"] + "==") == b"raw email"


def test_deleting_a_draft_never_fails_the_send():
    google.delete_draft("token", "r1", httpx.MockTransport(lambda r: httpx.Response(404)))
    google.delete_draft("token", "r1", httpx.MockTransport(lambda r: httpx.Response(500)))


def test_preview_highlights_typed_values_only_when_asked():
    plain, marked = mail.html(invite()), mail.html(invite(), highlight=True)
    assert "<mark" not in plain
    assert marked.count("<mark") == 5  # date and time, link, two interviewers, submit-by date
    assert "<mark" in marked.split("Interview Date &amp; Time:")[1].split("</tr>")[0]


def test_interview_form_errors_say_what_to_fix():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.core.security import require_csrf
    from app.api.routes import interviews as routes
    app.dependency_overrides[require_csrf] = lambda: SimpleNamespace(roles=frozenset({"hr"}))
    app.dependency_overrides[routes.get_db_session] = lambda: None
    try:
        response = TestClient(app).post("/staff/applications/1/interviews", json=payload(meeting_link="http://example"))
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 422 and response.json() == {"detail": "Use an https:// meeting link"}


def test_documents_received_once_count_for_later_rounds():
    sent = SimpleNamespace(documents=["Photocopy of Identity Card (IC) or Passport", "Portfolio"], documents_received_at=datetime.now(UTC))
    waiting = SimpleNamespace(documents=["Offer references"], documents_received_at=None)
    again = SimpleNamespace(documents=["  photocopy of identity card (ic)   or passport "], documents_received_at=datetime.now(UTC))
    assert interviews.received_documents([sent, waiting, again]) == ["Photocopy of Identity Card (IC) or Passport", "Portfolio"]


def test_the_next_round_only_asks_for_documents_not_received_yet(harness):
    h = harness
    signed_in(h)
    app_id = h.applications["bob"].id
    first = interview(h, round_name="First interview")
    first.documents = [mail.DEFAULT_DOCUMENTS[0]]
    h.db.commit()
    url = f"/staff/applications/{app_id}/interviews"
    assert h.client.get(url).json()["defaults"]["documents"] == mail.DEFAULT_DOCUMENTS  # asked for, not received yet
    first.documents_received_at = datetime.now(UTC)
    h.db.commit()
    data = h.client.get(url).json()
    assert data["defaults"]["documents"] == mail.DEFAULT_DOCUMENTS[1:]
    assert data["received_documents"] == [mail.DEFAULT_DOCUMENTS[0]]
