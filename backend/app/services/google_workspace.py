"""Google Workspace calls for interview invites: consent, Gmail drafts and Calendar events with Meet.

Each staff member connects their own account once; WeHire keeps only an encrypted refresh token and
creates drafts (never sends) and calendar events in that account. Tokens, codes and Google's replies are
never logged or returned to the browser. The OAuth state is signed and tied to the WeHire session, and
the PKCE verifier is derived from it, so nothing has to be stored between the redirect and the callback.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import quote, urlencode

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GMAIL_UPLOAD = "https://gmail.googleapis.com/upload/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
SCOPES = ("openid", "email", GMAIL_SCOPE, CALENDAR_SCOPE)
STATE_SECONDS = 600
TIMEOUT = 15

RECONNECT = "Your Google connection has expired or was removed. Connect Google again."


class GoogleError(Exception):
    def __init__(self, status, detail, code="google_error"):
        super().__init__(detail)
        self.status, self.detail, self.code = status, detail, code


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _secret(settings, purpose: bytes) -> bytes:
    if not settings.google_configured:
        raise GoogleError(503, "The Google connection is not set up on the server yet.", "not_configured")
    return hmac.new(settings.google_token_key.get_secret_value().encode(), b"wehire-google-v1:" + purpose, hashlib.sha256).digest()


def _fernet(settings):
    try:
        from cryptography.fernet import Fernet
    except ImportError:  # the image predates the dependency
        raise GoogleError(503, "Rebuild the backend image to enable the Google connection.", "not_configured") from None
    return Fernet(base64.urlsafe_b64encode(_secret(settings, b"token")))


def encrypt(settings, token: str) -> str:
    return _fernet(settings).encrypt(token.encode()).decode()


def decrypt(settings, value: str) -> str:
    fernet = _fernet(settings)
    from cryptography.fernet import InvalidToken
    try:
        return fernet.decrypt(value.encode()).decode()
    except InvalidToken:  # GOOGLE_TOKEN_KEY changed
        raise GoogleError(409, RECONNECT, "reconnect") from None


def make_state(settings, user_id: int, session_id: int, return_to: str) -> str:
    body = _b64(json.dumps({"u": user_id, "s": session_id, "e": int(time.time()) + STATE_SECONDS,
        "n": secrets.token_urlsafe(12), "r": return_to}, separators=(",", ":")).encode())
    return f"{body}.{_b64(hmac.new(_secret(settings, b'state'), body.encode(), hashlib.sha256).digest())}"


def read_state(settings, state: str, user_id: int, session_id: int) -> str:
    """The page to return to, once the state is proven to come from this session within ten minutes."""
    body, _, signature = state.partition(".")
    expected = _b64(hmac.new(_secret(settings, b"state"), body.encode(), hashlib.sha256).digest())
    if not body or not hmac.compare_digest(signature, expected):
        raise GoogleError(400, "The Google sign-in link is invalid. Start again from WeHire.")
    data = json.loads(_unb64(body))
    if data["u"] != user_id or data["s"] != session_id:
        raise GoogleError(400, "The Google sign-in was started in another session. Start again from WeHire.")
    if data["e"] < time.time():
        raise GoogleError(400, "The Google sign-in took too long. Start again from WeHire.")
    return data["r"]


def _verifier(settings, state: str) -> str:
    return _b64(hmac.new(_secret(settings, b"pkce"), state.encode(), hashlib.sha256).digest())


def auth_url(settings, state: str, login_hint: str | None = None) -> str:
    params = {"client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true",
        "state": state, "code_challenge": _b64(hashlib.sha256(_verifier(settings, state).encode()).digest()),
        "code_challenge_method": "S256"}
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URL}?{urlencode(params)}"


def _client(transport=None):
    return httpx.Client(timeout=TIMEOUT, transport=transport, trust_env=False)


def _post_token(form: dict, transport) -> httpx.Response:
    try:
        with _client(transport) as client:
            return client.post(TOKEN_URL, data=form)
    except httpx.HTTPError:
        raise GoogleError(502, "Google did not respond. Try again.") from None


def exchange(settings, code: str, state: str, transport=None) -> dict:
    """Trade the callback code for a refresh token; returns the account email, token and granted scopes."""
    response = _post_token({"code": code, "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret.get_secret_value(), "redirect_uri": settings.google_redirect_uri,
        "grant_type": "authorization_code", "code_verifier": _verifier(settings, state)}, transport)
    if response.status_code != 200:
        raise GoogleError(400, "Google sign-in did not complete. Try connecting again.")
    data = response.json()
    if not data.get("refresh_token"):
        raise GoogleError(400, "Google did not grant offline access. Try connecting again.")
    try:  # straight from Google's token endpoint over TLS, so the ID token needs no signature check here
        claims = json.loads(_unb64(data["id_token"].split(".")[1]))
    except (KeyError, IndexError, ValueError):
        raise GoogleError(400, "Google did not share the account email. Try connecting again.") from None
    if not claims.get("email") or claims.get("email_verified") is False:
        raise GoogleError(400, "Google did not share a verified account email. Try connecting again.")
    return {"email": claims["email"].lower(), "refresh_token": data["refresh_token"], "scopes": data.get("scope", "")}


def access_token(settings, refresh_token: str, transport=None) -> str:
    response = _post_token({"refresh_token": refresh_token, "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret.get_secret_value(), "grant_type": "refresh_token"}, transport)
    if response.status_code in (400, 401):
        raise GoogleError(409, RECONNECT, "reconnect")
    if response.status_code != 200 or not response.json().get("access_token"):
        raise GoogleError(502, "Google did not respond. Try again.")
    return response.json()["access_token"]


def revoke(refresh_token: str, transport=None) -> None:
    """Best effort: the token is forgotten locally whatever Google answers."""
    try:
        with _client(transport) as client:
            client.post(REVOKE_URL, data={"token": refresh_token})
    except httpx.HTTPError:
        pass


def _call(method: str, url: str, token: str, transport=None, *, allow=(), **kwargs) -> httpx.Response:
    try:
        with _client(transport) as client:
            headers = {"Authorization": f"Bearer {token}", **kwargs.pop("headers_extra", {})}
            response = client.request(method, url, headers=headers, **kwargs)
    except httpx.HTTPError:
        raise GoogleError(502, "Google did not respond. Try again.") from None
    if response.status_code in allow or response.is_success:
        return response
    if response.status_code == 401:
        raise GoogleError(409, RECONNECT, "reconnect")
    if response.status_code == 403:
        raise GoogleError(403, "Google refused the request. Check that the Gmail API and Google Calendar API are enabled "
            "for the WeHire project, then connect Google again and allow every permission.", "forbidden")
    raise GoogleError(502, "Google could not complete the request. Try again.")


def save_draft(token: str, raw: bytes, draft_id: str | None = None, transport=None) -> tuple[str, str]:
    """Create a Gmail draft, or replace an earlier one still in Drafts. Returns (draft id, message id)."""
    body = {"message": {"raw": _b64(raw)}}
    if draft_id:
        response = _call("PUT", f"{GMAIL}/drafts/{quote(draft_id, safe='')}", token, transport, allow=(404, 400), json={"id": draft_id, **body})
        if response.is_success:
            data = response.json()
            return data["id"], data["message"]["id"]
        # Sent or deleted since: start a new draft.
    data = _call("POST", f"{GMAIL}/drafts", token, transport, json=body).json()
    return data["id"], data["message"]["id"]


def send_message(token: str, raw: bytes, transport=None) -> str:
    """Send the email from the user's own Gmail; it lands in their Sent folder. Returns the message id."""
    return _call("POST", f"{GMAIL}/messages/send", token, transport, json={"raw": _b64(raw)}).json()["id"]


def send_upload(token: str, raw: bytes, transport=None) -> str:
    """Send a message with attachments through Gmail's upload endpoint, which takes the raw message as it is
    (the JSON route has a smaller size limit). Returns the message id."""
    return _call("POST", f"{GMAIL_UPLOAD}/messages/send?uploadType=media", token, transport,
                 content=raw, headers_extra={"Content-Type": "message/rfc822"}).json()["id"]


def delete_draft(token: str, draft_id: str, transport=None) -> None:
    """Best effort: a draft already sent or removed in Gmail is fine."""
    try:
        _call("DELETE", f"{GMAIL}/drafts/{quote(draft_id, safe='')}", token, transport, allow=(404, 400))
    except GoogleError:
        pass


def draft_url(email: str, message_id: str) -> str:
    return f"https://mail.google.com/mail/u/?authuser={quote(email)}#drafts?compose={quote(message_id, safe='')}"


def _meet_link(event: dict) -> str | None:
    if event.get("hangoutLink"):
        return event["hangoutLink"]
    for entry in (event.get("conferenceData") or {}).get("entryPoints") or []:
        if entry.get("entryPointType") == "video" and entry.get("uri"):
            return entry["uri"]
    return None


def save_event(token: str, event: dict, *, event_id: str | None = None, meet: bool = False, request_id: str = "",
               transport=None) -> tuple[str, str | None]:
    """Create or update the interviewers' calendar event; Google emails them the invite or the change.
    Returns (event id, Meet link or None)."""
    params = {"sendUpdates": "all", "conferenceDataVersion": "1"}
    body = dict(event)
    if meet:
        body["conferenceData"] = {"createRequest": {"requestId": request_id or secrets.token_hex(12),
            "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    if event_id:
        response = _call("PATCH", f"{CALENDAR}/{quote(event_id, safe='')}", token, transport, allow=(404, 410), params=params, json=body)
        if response.status_code in (404, 410):  # deleted in Google Calendar: create it again
            return save_event(token, event, meet=meet, request_id=request_id, transport=transport)
    else:
        response = _call("POST", CALENDAR, token, transport, params=params, json=body)
    data = response.json()
    link = _meet_link(data)
    if meet and not link:  # the Meet room can still be being created; read the event once more
        link = _meet_link(_call("GET", f"{CALENDAR}/{quote(data['id'], safe='')}", token, transport,
            params={"conferenceDataVersion": "1"}).json())
    return data["id"], link


def cancel_event(token: str, event_id: str, transport=None) -> None:
    _call("DELETE", f"{CALENDAR}/{quote(event_id, safe='')}", token, transport, allow=(404, 410), params={"sendUpdates": "all"})
