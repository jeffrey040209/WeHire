"""Interviews for shortlisted applications: scheduling, the candidate email, and Google Calendar and Gmail.

HR or the vacancy's hiring manager schedules an interview once the latest screening decision is Shortlist.
The candidate email follows the company format and is sent by a person: as a Gmail draft in their own
mailbox, or copied by hand. pending_email says which email the candidate still has to receive, so a
reschedule or cancellation is never silently left unsent. Google calls run after the interview is saved;
when one fails, the interview stays saved and the reason comes back as a warning.
"""
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import documents as document_store, interviews as store
from app.db.soft_delete import soft_delete
from app.services import audit, documents, google_workspace as google, interview_email as mail, vacancies
from app.services import interview_feedback  # imports this module back; used only inside functions

ROLE_LABELS = {"hr": "HR", "hiring_manager": "Hiring Manager"}
PLACE_FIELDS = ("starts_at", "duration_seconds", "mode", "meeting_link", "location")


class InterviewError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _now():
    return datetime.now(UTC)


def _aware(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)


def _scope(db, auth, app_id):
    try:
        application = documents.owned(db, app_id, auth.user.id, staff=True)
        vacancy = vacancies.scoped(db, application.vacancy_id, auth.user.id)
    except (documents.DocumentError, vacancies.VacancyError) as error:
        raise InterviewError(error.status, error.detail) from None
    return application, vacancy


def _interview(db, auth, interview_id, *, lock=False):
    row = store.get(db, interview_id, lock=lock)
    if row is None:
        raise InterviewError(404, "Interview not found")
    application, vacancy = _scope(db, auth, row.application_id)
    return row, application, vacancy


def _writable(vacancy, row=None):
    if vacancy.status == "archived":
        raise InterviewError(409, "Archived vacancy is read-only")
    if row is not None and row.status == "cancelled":
        raise InterviewError(409, "This interview was cancelled. Schedule a new one instead.")


def _display_name(user):
    name = " ".join(p for p in (user.first_name, user.last_name) if p)
    return name or user.email.split("@")[0].replace(".", " ").title()


def state(row, now=None):
    """Where the interview stands, for its badge and the Interviews tab filters."""
    now = now or _now()
    if row.status == "cancelled":
        return "cancel_pending" if row.pending_email == "cancel" else "cancelled"
    if row.pending_email == "invite":
        return "draft"
    if row.pending_email == "reschedule":
        return "update_pending"
    if _aware(row.starts_at) + timedelta(seconds=row.duration_seconds) <= now:
        return "held"
    if row.documents and row.documents_received_at is None:
        today = now.astimezone(mail.TIMEZONE).date()
        return "documents_overdue" if row.documents_due and row.documents_due < today else "documents_pending"
    return "ready"


def view(db, row, auth, now=None):
    starts = mail.local(_aware(row.starts_at))
    owner = store.user(db, row.calendar_owner_id) if row.calendar_owner_id else None
    return {"id": row.id, "application_id": row.application_id, "vacancy_id": row.vacancy_id, "round_name": row.round_name,
        "starts_at": _aware(row.starts_at).isoformat(), "starts_local": starts.strftime("%Y-%m-%dT%H:%M"),
        "starts_display": mail.when(row.starts_at), "duration_seconds": row.duration_seconds,
        "duration_minutes": row.duration_minutes, "mode": row.mode,
        "meeting_link": row.meeting_link, "location": row.location, "interviewers": row.interviewers,
        "documents": row.documents, "documents_due": row.documents_due.isoformat() if row.documents_due else None,
        "documents_due_display": mail.due(row.documents_due) if row.documents_due else None,
        "additional_info": row.additional_info, "preparation": row.preparation, "agenda": row.agenda,
        "status": row.status, "pending_email": row.pending_email, "state": state(row, now),
        "invite_sent_at": display_datetime(row.invite_sent_at), "documents_received_at": display_datetime(row.documents_received_at),
        "cancelled_at": display_datetime(row.cancelled_at), "created_at": display_datetime(row.created_at),
        "calendar": {"linked": bool(row.calendar_event_id), "mine": row.calendar_owner_id == auth.user.id,
            "owner": _display_name(owner) if owner else None},
        "gmail_draft": bool(row.gmail_draft_id and row.gmail_owner_id == auth.user.id)}


def staff_options(db, vacancy_id):
    return [{"user_id": user.id, "name": _display_name(user), "email": user.email,
             "role": ROLE_LABELS["hiring_manager" if "hiring_manager" in roles and "hr" not in roles else "hr"]}
            for user, roles in store.vacancy_staff(db, vacancy_id)]


def signature_for(db, user):
    row = store.signature(db, user.id)
    if row is not None:
        return {"name": row.name, "title": row.title, "phone": row.phone}
    return {"name": user.first_name or _display_name(user), "title": "", "phone": user.phone or ""}


def google_status(db, auth):
    settings = get_settings()
    row = store.connection(db, auth.user.id)
    scopes = set(row.scopes.split()) if row else set()
    return {"configured": settings.google_configured, "connected": row is not None, "email": row.google_email if row else None,
        "gmail": google.GMAIL_SCOPE in scopes, "calendar": google.CALENDAR_SCOPE in scopes}


def _document_key(name):
    return " ".join(str(name).split()).casefold()


def received_documents(rows):
    """Documents the candidate already sent for an earlier round (that round's documents were marked received),
    in the order first asked for. A cancelled round still counts: the documents arrived."""
    seen, out = set(), []
    for row in rows:
        if row.documents_received_at is None:
            continue
        for name in row.documents or []:
            if _document_key(name) not in seen:
                seen.add(_document_key(name))
                out.append(name)
    return out


def overview(db, auth, app_id):
    application, vacancy = _scope(db, auth, app_id)
    name, email, phone = store.candidate(db, application)
    decision = store.latest_decision(db, app_id)
    now = _now()
    rows = store.for_application(db, app_id)
    # A new round only asks for the documents not received in an earlier round.
    received = received_documents(rows)
    have = {_document_key(doc) for doc in received}
    defaults = mail.defaults()
    defaults = {**defaults, "documents": [doc for doc in defaults["documents"] if _document_key(doc) not in have]}
    return {"items": [view(db, row, auth, now) for row in rows],
        "decision": decision, "can_schedule": decision == "shortlist" and vacancy.status != "archived",
        "candidate": {"name": name, "email": email, "phone": phone}, "role": vacancy.title,
        "defaults": defaults, "received_documents": received, "staff": staff_options(db, vacancy.id),
        "signature": signature_for(db, auth.user), "google": google_status(db, auth)}


def _google(db, auth, scope):
    """(access token, connection) for the signed-in user; a revoked connection is forgotten so WeHire asks again."""
    settings = get_settings()
    row = store.connection(db, auth.user.id)
    if row is None:
        raise InterviewError(409, "Connect your Google account first.")
    if scope not in row.scopes.split():
        what = "Gmail" if scope == google.GMAIL_SCOPE else "Google Calendar"
        raise InterviewError(409, f"Google did not grant {what} access. Connect Google again and allow it.")
    try:
        return google.access_token(settings, google.decrypt(settings, row.refresh_token)), row
    except google.GoogleError as error:
        if error.code == "reconnect":
            soft_delete(db, row)
            db.commit()
        raise InterviewError(error.status, error.detail) from None


def _event(db, row, application, vacancy):
    name = store.candidate(db, application)[0] or f"Application {application.id}"
    start = mail.local(_aware(row.starts_at))
    end = start + timedelta(seconds=row.duration_seconds)
    details = [f"Candidate: {name}", f"Role: {vacancy.title}",
               "Type: " + ("Online" if row.mode == "online" else "In person"),
               *([f"Location: {row.location}"] if row.location else []),
               "Scheduled in WeHire. The candidate receives the invitation email separately."]
    return {"summary": f"{row.round_name}: {name} – {vacancy.title}", "description": "\n".join(details),
        "start": {"dateTime": start.isoformat(), "timeZone": str(mail.TIMEZONE)},
        "end": {"dateTime": end.isoformat(), "timeZone": str(mail.TIMEZONE)},
        "attendees": [{"email": p["email"]} for p in row.interviewers if p.get("email")],
        **({"location": row.location} if row.location else {}), "reminders": {"useDefault": True}}


def _sync_calendar(db, auth, row, application, vacancy, *, meet):
    """Create or update the interviewers' calendar event. Returns a warning, or None when it worked."""
    if row.calendar_event_id and row.calendar_owner_id != auth.user.id:
        owner = store.user(db, row.calendar_owner_id)
        return f"The calendar event is in {_display_name(owner) if owner else 'another'}'s Google Calendar; ask them to update it there."
    try:
        token, _ = _google(db, auth, google.CALENDAR_SCOPE)
        event_id, link = google.save_event(token, _event(db, row, application, vacancy), event_id=row.calendar_event_id,
            meet=meet, request_id=f"wehire-interview-{row.id}-{row.sequence}")
    except (InterviewError, google.GoogleError) as error:
        return f"The interview is saved, but the calendar event was not: {error.detail}"
    row.calendar_event_id, row.calendar_owner_id = event_id, auth.user.id
    warning = None
    if meet:
        if link:
            row.meeting_link = link
        else:
            warning = "Google did not return a Meet link. Add the meeting link yourself."
    db.commit()
    return warning


def _remove_calendar(db, auth, row):
    if not row.calendar_event_id:
        return None
    if row.calendar_owner_id != auth.user.id:
        owner = store.user(db, row.calendar_owner_id)
        return f"Remove the event from {_display_name(owner) if owner else 'its owner'}'s Google Calendar."
    try:
        token, _ = _google(db, auth, google.CALENDAR_SCOPE)
        google.cancel_event(token, row.calendar_event_id)
    except (InterviewError, google.GoogleError) as error:
        return f"The calendar event could not be removed: {error.detail}"
    row.calendar_event_id = row.calendar_owner_id = None
    db.commit()
    return None


def _values(data):
    return {"round_name": data.round_name, "starts_at": data.starts_at.replace(tzinfo=mail.TIMEZONE).astimezone(UTC),
        "duration_seconds": data.length_seconds, "mode": data.mode, "meeting_link": data.meeting_link or None,
        "location": data.location or None, "interviewers": [p.model_dump(mode="json") for p in data.interviewers],
        "documents": list(data.documents), "documents_due": data.documents_due, "additional_info": data.additional_info,
        "preparation": list(data.preparation), "agenda": list(data.agenda)}


def _future(data):
    if data.starts_at.replace(tzinfo=mail.TIMEZONE) < _now() - timedelta(minutes=5):
        raise InterviewError(422, "Choose an interview time in the future.")


def schedule(db, auth, app_id, data):
    application, vacancy = _scope(db, auth, app_id)
    document_store.application(db, app_id, lock=True)
    _writable(vacancy)
    if store.latest_decision(db, app_id) != "shortlist":
        raise InterviewError(409, "Shortlist the application before scheduling an interview.")
    _future(data)
    store.save_signature(db, auth.user.id, data.signature.model_dump())
    row = store.add(db, application_id=app_id, vacancy_id=vacancy.id, created_by_id=auth.user.id, status="scheduled",
        pending_email="invite", sequence=0, **_values(data))
    audit.record(db, "interview.scheduled", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=app_id)
    db.commit()
    warning = _sync_calendar(db, auth, row, application, vacancy, meet=data.mode == "online" and not data.meeting_link) if data.calendar else None
    return {"interview": view(db, row, auth), "warning": warning}


def update(db, auth, interview_id, data):
    row, application, vacancy = _interview(db, auth, interview_id, lock=True)
    _writable(vacancy, row)
    before = {key: getattr(row, key) for key in PLACE_FIELDS}
    store.save_signature(db, auth.user.id, data.signature.model_dump())
    for key, value in _values(data).items():
        setattr(row, key, value)
    moved = any(_aware(before[k]) != _aware(getattr(row, k)) if k == "starts_at" else before[k] != getattr(row, k) for k in PLACE_FIELDS)
    if moved:
        _future(data)
        row.sequence += 1
        if row.invite_sent_at is not None:
            row.pending_email = "reschedule"
    audit.record(db, "interview.updated", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()
    warning = None
    if data.calendar:
        warning = _sync_calendar(db, auth, row, application, vacancy, meet=data.mode == "online" and not data.meeting_link)
    elif row.calendar_event_id:
        warning = _remove_calendar(db, auth, row)
    return {"interview": view(db, row, auth), "warning": warning}


def _invite(db, auth, row, application, vacancy, kind):
    name, email, _ = store.candidate(db, application)
    settings = get_settings()
    return mail.Invite(kind=kind, interview_id=row.id, sequence=row.sequence, candidate_name=name or "there",
        candidate_email=email or "", role=vacancy.title, round_name=row.round_name, starts_at=_aware(row.starts_at),
        duration_seconds=row.duration_seconds, mode=row.mode, meeting_link=row.meeting_link, location=row.location,
        interviewers=row.interviewers, documents=row.documents, documents_due=row.documents_due,
        documents_received=row.documents_received_at is not None, additional_info=row.additional_info,
        preparation=row.preparation, agenda=row.agenda, signature=signature_for(db, auth.user),
        company=settings.interview_company_name)


def _kind(row, kind):
    kind = kind or row.pending_email or ("cancel" if row.status == "cancelled" else "invite")
    if (kind == "cancel") != (row.status == "cancelled"):
        raise InterviewError(409, "That email does not match the interview's status.")
    return kind


def email(db, auth, interview_id, kind=None):
    """The email to send now, for copying or Gmail's compose link."""
    row, application, vacancy = _interview(db, auth, interview_id)
    invite = _invite(db, auth, row, application, vacancy, _kind(row, kind))
    return {"kind": invite.kind, "to": invite.candidate_email, "subject": mail.subject(invite), "html": mail.html(invite),
        "text": mail.text(invite), "compose_url": mail.compose_url(invite)}


def preview(db, auth, app_id, data):
    """The email for the form as it stands, highlighted, before anything is saved."""
    application, vacancy = _scope(db, auth, app_id)
    name, email, _ = store.candidate(db, application)
    settings = get_settings()
    starts = (data.starts_at.replace(tzinfo=None).replace(tzinfo=mail.TIMEZONE) if data.starts_at
              else _now().astimezone(mail.TIMEZONE).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1))
    link = data.meeting_link or ("Google Meet link, created when you schedule" if data.mode == "online" and data.calendar else None)
    if link and "://" not in link and "." in link and " " not in link:
        link = f"https://{link}"
    signature = data.signature.model_dump()
    if not signature["name"]:
        signature = {**signature_for(db, auth.user), **{k: v for k, v in signature.items() if v}}
    invite = mail.Invite(kind=data.kind, interview_id=0, sequence=0, candidate_name=name or "there", candidate_email=email or "",
        role=vacancy.title, round_name=data.round_name or "interview", starts_at=starts, duration_seconds=data.length_seconds,
        mode=data.mode, meeting_link=link, location=data.location or None,
        interviewers=[p.model_dump() for p in data.interviewers if p.name], documents=list(data.documents),
        documents_due=data.documents_due, documents_received=False, additional_info=data.additional_info,
        preparation=list(data.preparation), agenda=list(data.agenda), signature=signature,
        company=settings.interview_company_name)
    return {"to": invite.candidate_email, "subject": mail.subject(invite), "html": mail.html(invite, highlight=True)}


def gmail_draft(db, auth, interview_id, kind=None):
    """Save the email as a draft in the user's own Gmail and return the link that opens it."""
    row, application, vacancy = _interview(db, auth, interview_id, lock=True)
    _writable(vacancy)
    invite = _invite(db, auth, row, application, vacancy, _kind(row, kind))
    token, connection = _google(db, auth, google.GMAIL_SCOPE)
    try:
        draft_id, message_id = google.save_draft(token, mail.mime(invite),
            row.gmail_draft_id if row.gmail_owner_id == auth.user.id else None)
    except google.GoogleError as error:
        raise InterviewError(error.status, error.detail) from None
    row.gmail_draft_id, row.gmail_owner_id = draft_id, auth.user.id
    audit.record(db, "interview.email_drafted", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()
    return {"url": google.draft_url(connection.google_email, message_id), "kind": invite.kind, "interview": view(db, row, auth)}


def _record_sent(db, auth, row, vacancy):
    if row.pending_email in ("invite", "reschedule") and row.invite_sent_at is None:
        row.invite_sent_at = _now()
    row.pending_email = None
    row.gmail_draft_id = row.gmail_owner_id = None
    audit.record(db, "interview.email_sent", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()


def mark_sent(db, auth, interview_id):
    """HR sent the email outside WeHire (copied, Gmail's compose link, or their own draft)."""
    row, _, vacancy = _interview(db, auth, interview_id, lock=True)
    _writable(vacancy)
    if row.pending_email is not None:
        _record_sent(db, auth, row, vacancy)
    return {"interview": view(db, row, auth)}


def send_email(db, auth, interview_id, kind=None):
    """Send the pending email from the user's own Gmail, exactly as previewed, and record it as sent."""
    row, application, vacancy = _interview(db, auth, interview_id, lock=True)
    _writable(vacancy)
    if row.pending_email is None:
        raise InterviewError(409, "There is no email waiting to be sent for this interview.")
    if (kind or row.pending_email) != row.pending_email:
        raise InterviewError(409, "The interview changed; refresh and check the email again.")
    invite = _invite(db, auth, row, application, vacancy, row.pending_email)
    if not invite.candidate_email:
        raise InterviewError(409, "There is no email address for this candidate. Copy the email and send it yourself.")
    token, connection = _google(db, auth, google.GMAIL_SCOPE)
    try:
        google.send_message(token, mail.mime(invite))
    except google.GoogleError as error:
        raise InterviewError(error.status, error.detail) from None
    if row.gmail_draft_id and row.gmail_owner_id == auth.user.id:
        google.delete_draft(token, row.gmail_draft_id)  # the sent copy replaces it
    _record_sent(db, auth, row, vacancy)
    return {"interview": view(db, row, auth), "sent_to": invite.candidate_email, "sent_from": connection.google_email}


def set_documents(db, auth, interview_id, received):
    row, _, vacancy = _interview(db, auth, interview_id, lock=True)
    _writable(vacancy, row)
    if received != (row.documents_received_at is not None):
        row.documents_received_at = _now() if received else None
        audit.record(db, "interview.documents_updated", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
        db.commit()
    return {"interview": view(db, row, auth)}


def cancel(db, auth, interview_id, notify):
    row, _, vacancy = _interview(db, auth, interview_id, lock=True)
    _writable(vacancy)
    if row.status == "cancelled":
        return {"interview": view(db, row, auth), "warning": None}
    row.status, row.cancelled_at = "cancelled", _now()
    # Only a candidate who already has the invite needs to hear it is off.
    row.pending_email = "cancel" if notify and row.invite_sent_at is not None else None
    row.gmail_draft_id = row.gmail_owner_id = None
    audit.record(db, "interview.cancelled", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()
    warning = _remove_calendar(db, auth, row)
    return {"interview": view(db, row, auth), "warning": warning}


def listing(db, auth):
    """Every interview on the user's vacancies, for the Interviews tab."""
    now = _now()
    rows = store.listing(db, auth.user.id)
    feedback = interview_feedback.progress(db, [row for row, _, _ in rows])
    items, decisions = [], {}
    for row, application, vacancy in rows:
        name, email, phone = store.candidate(db, application)
        if application.id not in decisions:
            decisions[application.id] = store.latest_decision(db, application.id)
        # Still shortlisted: another round can be booked (hold or reject since then means it can't).
        items.append({**view(db, row, auth, now), "candidate": {"name": name, "email": email, "phone": phone},
            "vacancy": {"id": vacancy.id, "title": vacancy.title, "status": vacancy.status}, "feedback": feedback.get(row.id),
            "shortlisted": decisions[application.id] == "shortlist"})
    return {"items": items, "google": google_status(db, auth), "timezone": str(mail.TIMEZONE)}


def _safe_return(path):
    return path if isinstance(path, str) and path.startswith("/staff") and "//" not in path and "\\" not in path else "/staff/interviews"


def connect_url(db, auth, return_to):
    settings = get_settings()
    try:
        state_token = google.make_state(settings, auth.user.id, auth.session.id, _safe_return(return_to))
    except google.GoogleError as error:
        raise InterviewError(error.status, error.detail) from None
    return {"url": google.auth_url(settings, state_token, login_hint=auth.user.email)}


def _with_flag(path, flag):
    return f"{path}{'&' if '?' in path else '?'}google={flag}"


def finish_connect(db, auth, code, state_token, error):
    """Handle Google's redirect back; returns the WeHire page to send the browser to."""
    settings = get_settings()
    try:
        back = google.read_state(settings, state_token or "", auth.user.id, auth.session.id)
    except (google.GoogleError, ValueError, KeyError):
        return _with_flag("/staff/interviews", "invalid")
    if error or not code:
        return _with_flag(back, "denied")
    try:
        data = google.exchange(settings, code, state_token)
        stored = google.encrypt(settings, data["refresh_token"])
    except google.GoogleError:
        return _with_flag(back, "failed")
    store.save_connection(db, auth.user.id, {"google_email": data["email"], "refresh_token": stored, "scopes": data["scopes"]})
    audit.record(db, "google.connected", actor_id=auth.user.id)
    db.commit()
    granted = set(data["scopes"].split())
    return _with_flag(back, "connected" if {google.GMAIL_SCOPE, google.CALENDAR_SCOPE} <= granted else "partial")


def disconnect(db, auth):
    settings = get_settings()
    row = store.connection(db, auth.user.id)
    if row is not None:
        try:
            google.revoke(google.decrypt(settings, row.refresh_token))
        except google.GoogleError:
            pass
        soft_delete(db, row)
        audit.record(db, "google.disconnected", actor_id=auth.user.id)
        db.commit()
    return google_status(db, auth)
