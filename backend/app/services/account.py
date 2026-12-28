"""A person's own account in Settings: photo, password, signed-in devices, data download and closing the account."""
from io import BytesIO
import re
import secrets

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select, update

from app.core.datetime_display import display_datetime
from app.core.security import aware, now, password_hasher, verify_password
from app.crud import documents as document_store
from app.models import AccountPhoto, AuthSession
from app.services import audit, documents

PHOTO_MAX_BYTES = 5 * 1024 * 1024
PHOTO_SIZE = 256
# Decoding stops past this many pixels, so a small file cannot expand into a huge image.
PHOTO_MAX_PIXELS = 40_000_000
CLOSED_DOMAIN = "closed.wehire.invalid"


class AccountError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


# ---- Photo -----------------------------------------------------------------------------------------------------

def _photo_row(db, user_id, *, include_deleted=False):
    query = select(AccountPhoto).where(AccountPhoto.user_id == user_id)
    return db.scalar(query.execution_options(include_deleted=include_deleted))


def photo_version(db, user_id):
    """Changes whenever the photo does, so browsers fetch the new one; None when there is no photo."""
    row = _photo_row(db, user_id)
    return int(aware(row.updated_at).timestamp()) if row and row.image else None


def photo(db, user_id):
    row = _photo_row(db, user_id)
    return row.image if row and row.image else None


def square_jpeg(data):
    """Any common image becomes a centred square JPEG of PHOTO_SIZE pixels, with camera rotation applied and
    metadata (location, camera) dropped."""
    if len(data) > PHOTO_MAX_BYTES:
        raise AccountError(413, "Choose an image under 5 MB")
    Image.MAX_IMAGE_PIXELS = PHOTO_MAX_PIXELS
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise AccountError(415, "Choose a JPG, PNG or WebP image")
            image = ImageOps.exif_transpose(image)
            square = ImageOps.fit(image.convert("RGB"), (PHOTO_SIZE, PHOTO_SIZE), Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise AccountError(415, "This file could not be read as an image. Choose a JPG, PNG or WebP image") from None
    out = BytesIO()
    square.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()


def set_photo(db, user, data):
    image = square_jpeg(data)
    row = _photo_row(db, user.id, include_deleted=True)
    if row is None:
        db.add(AccountPhoto(user_id=user.id, image=image))
    else:
        row.image, row.deleted_at, row.updated_at = image, None, now()
    audit.record(db, "account.photo_updated", actor_id=user.id)
    db.commit()


def remove_photo(db, user):
    row = _photo_row(db, user.id)
    if row is not None:
        row.image, row.deleted_at = b"", now()
        audit.record(db, "account.photo_removed", actor_id=user.id)
        db.commit()


# ---- Password and devices --------------------------------------------------------------------------------------

def change_password(db, auth, current, new):
    """Needs the current password. Every other device is signed out; this one stays signed in."""
    if not verify_password(auth.user.password_hash, current if len(current) <= 1024 else ""):
        raise AccountError(400, "Your current password is not correct")
    if current == new:
        raise AccountError(400, "Choose a password different from your current one")
    auth.user.password_hash = password_hasher.hash(new)
    ended = _end_sessions(db, auth.user.id, keep=auth.session.id)
    audit.record(db, "account.password_changed", actor_id=auth.user.id)
    db.commit()
    return ended


_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser/", "Samsung Internet"), ("Firefox/", "Firefox"),
             ("FxiOS/", "Firefox"), ("CriOS/", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
_SYSTEMS = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
            ("Mac OS X", "macOS"), ("Macintosh", "macOS"), ("CrOS", "ChromeOS"), ("Linux", "Linux"))


def device(user_agent):
    """'Chrome on macOS' from a browser's user agent; 'Unknown device' when it says nothing useful."""
    ua = user_agent or ""
    browser = next((name for mark, name in _BROWSERS if mark in ua), None)
    system = next((name for mark, name in _SYSTEMS if re.search(re.escape(mark), ua)), None)
    if browser and system:
        return f"{browser} on {system}"
    return browser or system or "Unknown device"


def _live(user_id):
    return (AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None), AuthSession.expires_at > now())


def sessions(db, auth):
    rows = db.scalars(select(AuthSession).where(*_live(auth.user.id)).order_by(AuthSession.created_at.desc())).all()
    items = [{"id": row.id, "device": device(row.user_agent), "signed_in_at": display_datetime(row.created_at),
              "current": row.id == auth.session.id} for row in rows]
    return {"items": sorted(items, key=lambda item: not item["current"])}


def _end_sessions(db, user_id, *, keep=None, only=None):
    query = update(AuthSession).where(*_live(user_id))
    if keep is not None:
        query = query.where(AuthSession.id != keep)
    if only is not None:
        query = query.where(AuthSession.id == only)
    return db.execute(query.values(revoked_at=now()).execution_options(synchronize_session=False)).rowcount


def end_session(db, auth, session_id):
    if session_id == auth.session.id:
        raise AccountError(400, "Use Sign out to end this session")
    if not _end_sessions(db, auth.user.id, only=session_id):
        raise AccountError(404, "That session has already ended")
    audit.record(db, "account.session_ended", actor_id=auth.user.id)
    db.commit()


def end_other_sessions(db, auth):
    ended = _end_sessions(db, auth.user.id, keep=auth.session.id)
    audit.record(db, "account.sessions_ended", actor_id=auth.user.id)
    db.commit()
    return ended


# ---- Candidate privacy -----------------------------------------------------------------------------------------

def export(db, auth):
    """What WeHire holds about a candidate that they can see in the portal, as one JSON document. Staff notes, scores
    and decisions are the company's assessment and are not included."""
    user = auth.user
    audit.record(db, "account.data_exported", actor_id=user.id)
    db.commit()
    applications = documents.contexts(db, user.id)["items"]
    for item in applications:
        item["resumes"] = [{"file_name": row.original_filename, "version": row.version, "uploaded_at": aware(row.created_at).isoformat()}
                           for row in document_store.versions(db, item["application_id"])]
        for key in ("can_submit", "can_submit_assessments", "reapply_available_at"):
            item.pop(key, None)
    return {"exported_at": now().isoformat(),
            "account": {"email": user.email, "first_name": user.first_name, "last_name": user.last_name, "phone": user.phone,
                        "created_at": aware(user.created_at).isoformat(), "has_photo": photo(db, user.id) is not None},
            "applications": applications}


def close(db, auth, password):
    """Closes a candidate account: signs out everywhere, blocks sign-in and removes the name, contact details and photo.
    Applications stay with the company as its hiring records, without the account's details."""
    user = auth.user
    if not verify_password(user.password_hash, password if len(password) <= 1024 else ""):
        raise AccountError(400, "Your password is not correct")
    _end_sessions(db, user.id)
    row = _photo_row(db, user.id)
    if row is not None:
        row.image, row.deleted_at = b"", now()
    user.email, user.first_name, user.last_name, user.phone = f"closed-{user.id}@{CLOSED_DOMAIN}", None, None, None
    user.job_title = user.department = None
    user.is_active, user.password_hash = False, password_hasher.hash(secrets.token_urlsafe(32))
    audit.record(db, "account.closed", actor_id=user.id)
    db.commit()
