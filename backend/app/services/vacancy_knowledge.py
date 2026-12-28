"""A vacancy's Knowledge Base: project files shared with every staff member assigned to the vacancy, and
used by AI when it drafts the role description and the scorecard (see vacancy_context).

Files are stored and read by the document library (the uploader owns the library file); the Knowledge Base entry
shares that file with the vacancy's staff and always follows its latest version. Reading runs locally in the
worker's library index job, so its status here is live: reading, ready, or why it could not be read.
"""
import hashlib
from datetime import UTC
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.file_names import numbered
from app.crud import jobs as job_store, library as library_store, vacancies as vacancy_store
from app.models import (LibraryChunk, LibraryDocument, User, Vacancy, VacancyAssignment, VacancyKnowledgeDocument,
                        VacancyLifecycle)
from app.services import audit, library, vacancy_context
from app.services import documents as document_service
from app.services.interview_feedback import _stamp

# A draft searches at most 20 documents (RetrievalRequest), so a vacancy holds at most 20.
MAX_ITEMS = 20
# Library reading states, in the words the page shows.
STATES = {"uploaded": "reading", "processing": "reading", "ready": "ready", "awaiting_configuration": "ready",
          "needs_ocr": "needs_ocr", "failed": "failed"}


class KnowledgeError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


def _vacancy(db, user_id, vacancy_id, *, write=False):
    try:
        library.staff(db, user_id)
    except library.LibraryError as error:
        raise KnowledgeError(error.status, error.detail) from None
    vacancy = vacancy_store.scoped_vacancy(db, vacancy_id, user_id)
    if vacancy is None:
        raise KnowledgeError(404, "Vacancy not found")
    if write and vacancy.status == "archived":
        raise KnowledgeError(409, "This vacancy is archived, so its Knowledge Base is read-only.")
    return vacancy


def _name(user):
    if user is None:
        return "Someone"
    return " ".join(p for p in (user.first_name, user.last_name) if p) or user.email.split("@")[0].replace(".", " ").title()


def _entry(db, vacancy_id, item_id):
    row = db.scalar(select(VacancyKnowledgeDocument).where(VacancyKnowledgeDocument.id == item_id,
                                                          VacancyKnowledgeDocument.vacancy_id == vacancy_id))
    if row is None:
        raise KnowledgeError(404, "Knowledge Base item not found")
    return row


def _latest(db, document_id):
    """The library file's latest version, or None when the file was archived from the library."""
    if db.get(LibraryDocument, document_id) is None:
        return None
    versions = library_store.versions(db, document_id)
    return versions[0] if versions else None


def _sections(db, version):
    index = library_store.index_for_job(db, version.latest_job_id) if version.latest_job_id else None
    if index is None:
        return 0
    return db.scalar(select(func.count()).select_from(LibraryChunk).where(LibraryChunk.index_id == index.id)) or 0


def view(db, row, users):
    base = {"id": row.id, "added_by": _name(users.get(row.added_by)), "added_at": _stamp(row.created_at)}
    version = _latest(db, row.document_id)
    if version is None:
        return {**base, "kind": "file", "title": "Removed file", "state": "unavailable"}
    status = library.view_version(db, version)["status"]
    state = STATES.get(status, "failed")
    item = {**base, "kind": "file", "title": version.original_filename, "file_type": version.file_type,
            "size_bytes": version.size_bytes, "version": version.version, "state": state,
            "sections": _sections(db, version) if state == "ready" else 0}
    if state == "reading":
        item["reading"] = _reading(db, version)
    return item


def _utc(value):
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


def _reading(db, version):
    """Where reading has got to, for the page's progress bar: waiting for the worker, or how long it has been at it.

    The worker reads a file in one pass and saves it at the end, so this is timing, not a count of pages done."""
    job = job_store.get(db, version.latest_job_id) if version.latest_job_id else None
    if job is None:
        return {"stage": "queued", "elapsed": 0}
    now = job_store.clock(db)
    running = job.status == "running" and job.started_at is not None
    since = _utc(job.started_at if running else job.created_at)
    return {"stage": "running" if running else "queued", "elapsed": round(max(0.0, (_utc(now) - since).total_seconds()), 1)}


def _rows(db, vacancy_id):
    return list(db.scalars(select(VacancyKnowledgeDocument).where(VacancyKnowledgeDocument.vacancy_id == vacancy_id)
                           .order_by(VacancyKnowledgeDocument.id.desc())))


def overview(db, user_id):
    """The open vacancies the user is on, with how many Knowledge Base items each has. Archived ones are left out:
    nothing can be added to them, and their files stay readable from their vacancy."""
    try:
        library.staff(db, user_id)
    except library.LibraryError as error:
        raise KnowledgeError(error.status, error.detail) from None
    counts = dict(db.execute(select(VacancyKnowledgeDocument.vacancy_id, func.count())
                             .group_by(VacancyKnowledgeDocument.vacancy_id)).all())
    vacancies = db.scalars(select(Vacancy).where(Vacancy.id.in_(
        select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)),
        Vacancy.id.not_in(select(VacancyLifecycle.vacancy_id).where(VacancyLifecycle.status == "archived")))
        .order_by(Vacancy.id))
    order = {"approved": 0, "draft": 1}
    items = sorted(({"id": v.id, "title": v.title, "status": v.status, "count": counts.get(v.id, 0)} for v in vacancies),
                   key=lambda v: (order.get(v["status"], 1), v["title"].casefold()))
    return {"vacancies": items, "max_bytes": get_settings().rag_upload_max_bytes}


def listing(db, user_id, vacancy_id):
    vacancy = _vacancy(db, user_id, vacancy_id)
    rows = _rows(db, vacancy.id)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.added_by for r in rows})))} if rows else {}
    items = [view(db, row, users) for row in rows]
    return {"vacancy": {"id": vacancy.id, "title": vacancy.title, "status": vacancy.status},
            "editable": vacancy.status != "archived", "items": items,
            "size_bytes": sum(i.get("size_bytes") or 0 for i in items)}


def unused(db, user_id, vacancy_id, version_id):
    """Ready files the version's saved AI description and scorecard did not read (see vacancy_context.unused)."""
    vacancy = _vacancy(db, user_id, vacancy_id)
    record = vacancy_store.configuration(db, vacancy.id, version_id)
    if record is None:
        raise KnowledgeError(404, "Vacancy version not found")
    return vacancy_context.unused(db, record)


def _room(db, vacancy_id):
    if db.scalar(select(func.count()).select_from(VacancyKnowledgeDocument)
                 .where(VacancyKnowledgeDocument.vacancy_id == vacancy_id)) >= MAX_ITEMS:
        raise KnowledgeError(409, f"A vacancy can hold at most {MAX_ITEMS} Knowledge Base items.")


def _commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise KnowledgeError(409, "The Knowledge Base changed at the same time; reload and try again") from None


def _identical(db, vacancy_id, data):
    """The vacancy's Knowledge Base entry whose current file has exactly these bytes, with that file; else None.
    Only files of the same size are read, and a vacancy holds at most MAX_ITEMS files."""
    for row in _rows(db, vacancy_id):
        version = _latest(db, row.document_id)
        if version is not None and version.size_bytes == len(data) and library_store.content(db, version.id) == data:
            return row, version
    return None


def upload(db, user_id, vacancy_id, name, data, kind, key):
    """Store the file in the uploader's library (which queues its reading), then share it with the vacancy.

    Like CV Upload: a file identical to one already in this Knowledge Base is not added or read again (the
    answer names the file it matches), and a different file under a name already in use gets a number, so
    both are kept and can be told apart."""
    vacancy = _vacancy(db, user_id, vacancy_id, write=True)
    # Library receipts hold keys of up to 128 characters, so the vacancy-scoped key is hashed.
    library_key = "kb-" + hashlib.sha256(f"{vacancy.id}:{key}".encode()).hexdigest()
    previous = library_store.receipt(db, user_id, library_key)
    replayed = library_store.version(db, previous.version_id) if previous else None
    if replayed is not None:
        saved_as = replayed.original_filename  # a retried upload keeps the name it was given the first time
    else:
        same = _identical(db, vacancy.id, data)
        if same is not None:
            row, version = same
            return {**listing(db, user_id, vacancy.id), "duplicate_of": {"id": row.id, "title": version.original_filename}}
        _room(db, vacancy.id)
        saved_as = numbered(name, [v.original_filename for row in _rows(db, vacancy.id) if (v := _latest(db, row.document_id))])
    try:
        stored = library.upload(db, user_id, saved_as, data, kind, library_key)
    except library.LibraryError as error:
        raise KnowledgeError(error.status, error.detail) from None
    exists = db.scalar(select(VacancyKnowledgeDocument).where(VacancyKnowledgeDocument.vacancy_id == vacancy.id,
                                                             VacancyKnowledgeDocument.document_id == stored["id"]))
    if exists is None:  # A replayed upload is already shared.
        db.add(VacancyKnowledgeDocument(vacancy_id=vacancy.id, document_id=stored["id"], added_by=user_id))
        audit.record(db, "vacancy.knowledge_added", actor_id=user_id, vacancy_id=vacancy.id)
        _commit(db)
    return {**listing(db, user_id, vacancy.id), "saved_as": saved_as}


def remove(db, user_id, vacancy_id, item_id):
    """Take an item out of the vacancy's Knowledge Base; the uploader's library file stays."""
    vacancy = _vacancy(db, user_id, vacancy_id, write=True)
    row = _entry(db, vacancy.id, item_id)
    row.removed_by = user_id
    row.deleted_at = job_store.clock(db)
    audit.record(db, "vacancy.knowledge_removed", actor_id=user_id, vacancy_id=vacancy.id)
    _commit(db)
    return listing(db, user_id, vacancy.id)


def retry(db, user_id, vacancy_id, item_id, key):
    """Read a file again after it failed; anyone on the vacancy may ask."""
    vacancy = _vacancy(db, user_id, vacancy_id, write=True)
    row = _entry(db, vacancy.id, item_id)
    version = _latest(db, row.document_id)
    if version is None:
        raise KnowledgeError(409, "This file was removed from the library, so it can't be read again")
    document = db.get(LibraryDocument, row.document_id)
    job = library.enqueue(db, document, version, user_id, "kb-retry-" + hashlib.sha256(f"{row.id}:{key}".encode()).hexdigest()[:32])
    audit.record(db, "library.reindex_requested", actor_id=user_id, job_id=job.id)
    _commit(db)
    return listing(db, user_id, vacancy.id)


def download(db, user_id, vacancy_id, item_id):
    vacancy = _vacancy(db, user_id, vacancy_id)
    row = _entry(db, vacancy.id, item_id)
    version = _latest(db, row.document_id)
    if version is None:
        raise KnowledgeError(404, "This file was removed from the library")
    return library_store.content(db, version.id), document_service.MEDIA[version.file_type], {
        "Content-Disposition": f"attachment; filename=project.{version.file_type}; filename*=UTF-8''{quote(version.original_filename, safe='')}",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'"}
