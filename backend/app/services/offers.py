"""Job offers for shortlisted candidates: record the terms, send the offer email, and record the candidate's answer.

HR prepares the offer while it is a draft (terms, the email's document list and guideline, the files to attach),
then sends the email from their own Gmail or copies it and marks it as sent. A sent offer is fixed; only the answer
is recorded after that. Accepted shows as Hired on the Pipeline. Declined is also saved as the application's reject
decision, as on the review page, so Pipeline and Applications agree.
"""
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import PurePath

from app.core.config import get_settings
from app.crud import documents as document_store, interviews as interview_store, offers as store, review as review_store
from app.db.soft_delete import soft_delete
from app.services import audit, google_workspace as google, interviews, offer_email as mail, review
from app.services.interview_email import TIMEZONE, local

Error = interviews.InterviewError

MAX_FILES = 10
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 10 * 1024 * 1024
# extension -> (media type, how the file starts)
FILE_TYPES = {
    "pdf": ("application/pdf", (b"%PDF",)),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (b"PK\x03\x04",)),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (b"PK\x03\x04",)),
    "doc": ("application/msword", (b"\xd0\xcf\x11\xe0",)),
    "xls": ("application/vnd.ms-excel", (b"\xd0\xcf\x11\xe0",)),
    "png": ("image/png", (b"\x89PNG",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
}


def _now():
    return datetime.now(UTC)


def _today():
    return _now().astimezone(TIMEZONE).date()


def _get(db, auth, offer_id, *, lock=False):
    row = store.get(db, offer_id, lock=lock)
    if row is None:
        raise Error(404, "Offer not found")
    application, vacancy = interviews._scope(db, auth, row.application_id)
    return row, application, vacancy


def _name(db, user_id):
    user = interview_store.user(db, user_id) if user_id else None
    return interviews._display_name(user) if user else None


def _stamp(value):
    """e.g. 29 Dec 2026, 17:48 (Malaysia time)."""
    if value is None:
        return None
    at = local(value)
    return f"{at.day} {at:%b %Y, %H:%M}"


def _size(n):
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, round(n / 1024))} KB"


def view(db, row):
    files = store.attachments(db, row.id)
    return {"id": row.id, "application_id": row.application_id, "status": row.status, "position": row.position,
        "salary": str(row.salary) if row.salary is not None else None, "salary_period": row.salary_period,
        "start_date": row.start_date.isoformat() if row.start_date else None,
        "start_date_display": mail.day(row.start_date) if row.start_date else None,
        "reply_by": row.reply_by.isoformat() if row.reply_by else None,
        "reply_by_display": mail.day(row.reply_by) if row.reply_by else None,
        "reply_overdue": row.status == "sent" and row.reply_by is not None and row.reply_by < _today(),
        "documents": row.documents, "guideline": row.guideline, "password_hint": row.password_hint, "cc": row.cc,
        "decline_reason": row.decline_reason, "sent_at": _stamp(row.sent_at), "sent_by": _name(db, row.sent_by_id),
        "responded_at": _stamp(row.responded_at), "responded_by": _name(db, row.responded_by_id),
        "attachments": [{"id": f.id, "filename": f.filename, "media_type": f.media_type, "size": _size(f.size_bytes)} for f in files]}


def _editable(db, app_id, vacancy, row):
    """None when the offer can be prepared now, else why not."""
    if vacancy.status == "archived":
        return "This vacancy is archived."
    if row is not None and row.status != "draft":
        return "This offer was already sent. Record the candidate's answer instead."
    if interview_store.latest_decision(db, app_id) != "shortlist":
        return "Only a shortlisted candidate can get an offer."
    return None


def overview(db, auth, app_id):
    application, vacancy = interviews._scope(db, auth, app_id)
    row = store.for_application(db, app_id)
    name, email, _ = interview_store.candidate(db, application)
    blocked = _editable(db, app_id, vacancy, row)
    return {"offer": view(db, row) if row else None, "can_edit": blocked is None, "blocked": blocked,
        "can_respond": row is not None and row.status == "sent" and vacancy.status != "archived",
        "candidate": {"name": name, "email": email}, "role": vacancy.title, "vacancy_id": vacancy.id,
        "defaults": {**mail.defaults(), "position": vacancy.title, "reply_by": (_today() + timedelta(days=7)).isoformat()},
        "signature": interviews.signature_for(db, auth.user), "google": interviews.google_status(db, auth)}


def _values(data):
    return {"position": data.position, "salary": data.salary, "salary_period": data.salary_period, "start_date": data.start_date,
        "reply_by": data.reply_by, "documents": list(data.documents), "guideline": list(data.guideline),
        "password_hint": data.password_hint, "cc": [str(address) for address in data.cc]}


def save(db, auth, app_id, data):
    """Create or update the draft offer, and keep the sender's signature for their next emails."""
    application, vacancy = interviews._scope(db, auth, app_id)
    document_store.application(db, app_id, lock=True)
    row = store.for_application(db, app_id, lock=True)
    blocked = _editable(db, app_id, vacancy, row)
    if blocked:
        raise Error(409, blocked)
    interview_store.save_signature(db, auth.user.id, data.signature.model_dump())
    if row is None:
        row = store.add(db, application_id=app_id, vacancy_id=vacancy.id, created_by_id=auth.user.id, status="draft", **_values(data))
    else:
        for key, value in _values(data).items():
            setattr(row, key, value)
    audit.record(db, "offer.saved", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=app_id)
    db.commit()
    return overview(db, auth, app_id)


def _email(db, auth, application, vacancy, values, signature, *, attachments=()):
    name, email, _ = interview_store.candidate(db, application)
    return mail.OfferEmail(candidate_name=name or "there", candidate_email=email or "", position=values["position"],
        documents=values["documents"], guideline=values["guideline"], reply_by=values["reply_by"],
        password_hint=values["password_hint"], signature=signature, company=get_settings().interview_company_name,
        cc=values["cc"], attachments=list(attachments))


def preview(db, auth, app_id, data):
    """The email for the form as it stands, with the typed values highlighted, before anything is saved."""
    application, vacancy = interviews._scope(db, auth, app_id)
    signature = data.signature.model_dump()
    offer = _email(db, auth, application, vacancy, _values(data), signature)
    return {"to": offer.candidate_email, "cc": offer.cc, "subject": mail.subject(offer), "html": mail.html(offer, highlight=True)}


def _stored(row):
    return {"position": row.position, "documents": row.documents, "guideline": row.guideline, "reply_by": row.reply_by,
        "password_hint": row.password_hint, "cc": row.cc}


def email(db, auth, offer_id):
    """The email to send, for copying or Gmail's compose link (the files are attached by hand there)."""
    row, application, vacancy = _get(db, auth, offer_id)
    offer = _email(db, auth, application, vacancy, _stored(row), interviews.signature_for(db, auth.user))
    return {"to": offer.candidate_email, "cc": offer.cc, "subject": mail.subject(offer), "html": mail.html(offer),
        "text": mail.text(offer), "compose_url": mail.compose_url(offer),
        "attachments": [f.filename for f in store.attachments(db, row.id)]}


# ---------- files ----------

def clean_filename(value):
    name = PurePath((value or "").replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    return name[-255:] or "attachment"


def _file_type(filename, data):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    kind = FILE_TYPES.get(ext)
    if kind is None:
        raise Error(415, "Attach a PDF, Word, Excel, PNG or JPG file.")
    media, starts = kind
    if not data.startswith(starts):
        raise Error(415, f"That file is not a real .{ext} file.")
    return media


def add_attachment(db, auth, offer_id, filename, data):
    row, _, vacancy = _get(db, auth, offer_id, lock=True)
    blocked = _editable(db, row.application_id, vacancy, row)
    if blocked:
        raise Error(409, blocked)
    if not data:
        raise Error(422, "That file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise Error(413, f"Attach files up to {MAX_FILE_BYTES // 1024 // 1024} MB each.")
    name = clean_filename(filename)
    media = _file_type(name, data)
    existing = store.attachments(db, row.id)
    if len(existing) >= MAX_FILES:
        raise Error(409, f"An offer can carry up to {MAX_FILES} files.")
    if sum(f.size_bytes for f in existing) + len(data) > MAX_TOTAL_BYTES:
        raise Error(413, f"The offer's files can add up to {MAX_TOTAL_BYTES // 1024 // 1024} MB.")
    store.add_attachment(db, offer_id=row.id, uploaded_by_id=auth.user.id, filename=name, media_type=media,
                         size_bytes=len(data), file_bytes=data)
    audit.record(db, "offer.attachment_added", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()
    return overview(db, auth, row.application_id)


def remove_attachment(db, auth, offer_id, attachment_id):
    row, _, vacancy = _get(db, auth, offer_id, lock=True)
    blocked = _editable(db, row.application_id, vacancy, row)
    if blocked:
        raise Error(409, blocked)
    item = store.attachment(db, row.id, attachment_id)
    if item is None:
        raise Error(404, "File not found")
    soft_delete(db, item)
    audit.record(db, "offer.attachment_removed", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()
    return overview(db, auth, row.application_id)


def download_attachment(db, auth, offer_id, attachment_id):
    row, _, _ = _get(db, auth, offer_id)
    item = store.attachment(db, row.id, attachment_id)
    if item is None:
        raise Error(404, "File not found")
    safe = item.filename.encode("ascii", "replace").decode().replace('"', "")
    return item.file_bytes, item.media_type, {"Content-Disposition": f'attachment; filename="{safe}"'}


# ---------- sending and the answer ----------

def _ready(db, row, application):
    """The offer must be a complete draft before it goes out."""
    if row.status != "draft":
        raise Error(409, "This offer was already sent.")
    missing = [label for label, value in (("the salary", row.salary), ("the start date", row.start_date),
                                           ("the reply-by date", row.reply_by)) if value is None]
    if missing:
        raise Error(409, f"Add {', '.join(missing)} before sending the offer.")
    if interview_store.latest_decision(db, application.id) != "shortlist":
        raise Error(409, "Only a shortlisted candidate can get an offer.")


def _record_sent(db, auth, row, vacancy):
    row.status, row.sent_at, row.sent_by_id = "sent", _now(), auth.user.id
    audit.record(db, "offer.sent", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()


def send(db, auth, offer_id):
    """Send the offer from the user's own Gmail with its files, exactly as previewed, and record it as sent."""
    row, application, vacancy = _get(db, auth, offer_id, lock=True)
    interviews._writable(vacancy)
    _ready(db, row, application)
    files = [(f.filename, f.media_type, f.file_bytes) for f in store.attachments(db, row.id)]
    offer = _email(db, auth, application, vacancy, _stored(row), interviews.signature_for(db, auth.user), attachments=files)
    if not offer.candidate_email:
        raise Error(409, "There is no email address for this candidate. Copy the email and send it yourself.")
    token, connection = interviews._google(db, auth, google.GMAIL_SCOPE)
    try:
        google.send_upload(token, mail.mime(offer))
    except google.GoogleError as error:
        raise Error(error.status, error.detail) from None
    _record_sent(db, auth, row, vacancy)
    return {**overview(db, auth, row.application_id), "sent_to": offer.candidate_email, "sent_from": connection.google_email}


def mark_sent(db, auth, offer_id):
    """HR sent the offer outside WeHire (copied, or Gmail's compose link with the files attached by hand)."""
    row, application, vacancy = _get(db, auth, offer_id, lock=True)
    interviews._writable(vacancy)
    _ready(db, row, application)
    _record_sent(db, auth, row, vacancy)
    return overview(db, auth, row.application_id)


def respond(db, auth, offer_id, data):
    """Record the candidate's answer. Declined also becomes the application's reject decision."""
    row, application, vacancy = _get(db, auth, offer_id, lock=True)
    interviews._writable(vacancy)
    if row.status != "sent":
        raise Error(409, "Send the offer, or mark it as sent, before recording the answer.")
    reason = data.reason or None
    if data.outcome == "declined" and interview_store.latest_decision(db, application.id) != "reject":
        remark = f"Offer declined: {reason}" if reason else "Offer declined"
        current = review.view(db, auth, application.id)
        recommendation = (current.get("recommendation") or {}).get("id")
        review_store.add_decision(db, application_id=application.id, recommendation_id=recommendation, actor_id=auth.user.id,
            outcome="reject", remark=remark, idempotency_key=f"offer-{row.id}-{secrets.token_hex(8)}",
            request_data={"outcome": "reject", "remark": remark, "recommendation_id": recommendation,
                          "review_context": current["review_context"], "offer_id": row.id, "offer_outcome": "declined"})
    row.status, row.responded_at, row.responded_by_id = data.outcome, _now(), auth.user.id
    row.decline_reason = reason if data.outcome == "declined" else None
    audit.record(db, "offer.responded", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=application.id)
    db.commit()
    return overview(db, auth, row.application_id)
