"""Private staff file lifecycle; no project/group setup is needed."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.core.security import role_names
from app.crud import library as store, jobs as job_store
from app.services import audit
from app.services import rag_providers
from app.services import documents as document_service
from app.schemas.library import IndexSnapshot


class LibraryError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


def staff(db, user_id, lock=False):
    user = store.user(db, user_id, lock)
    if user is None or not role_names(db, user_id).intersection({"hr", "hiring_manager"}):
        raise LibraryError(403, "Staff access required")
    return user


def owned(db, document_id, user_id, lock=False):
    staff(db, user_id)
    document = store.document(db, document_id, user_id, lock)
    if document is None: raise LibraryError(404, "Document not found")
    return document


def validate(data, name):
    settings = get_settings()
    if not data or len(data) > settings.rag_upload_max_bytes:
        raise LibraryError(413, "File is empty or exceeds the document size limit")
    limits = {"max_bytes": settings.rag_upload_max_bytes, "max_pages": settings.resume_max_pages,
        "max_uncompressed": settings.resume_docx_max_uncompressed_bytes}
    try:
        result = subprocess.run([sys.executable, "-m", "app.services.resume_validation", json.dumps(limits)],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=settings.resume_validation_timeout_seconds, cwd=Path(__file__).resolve().parents[2],
            env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"})
        output = json.loads(result.stdout) if result.returncode == 0 and len(result.stdout) < 1000 else {}
    except (ValueError, OSError, subprocess.TimeoutExpired): output = {}
    if not isinstance(output, dict): output = {}
    kind = output.get("file_type")
    if kind not in document_service.MEDIA: raise LibraryError(422, document_service.ERRORS.get(output.get("error"), "Upload a safe, readable PDF or DOCX"))
    if Path(name).suffix.lower() != "." + kind: raise LibraryError(415, "File extension does not match contents")
    return kind


def view_version(db, row):
    job = job_store.get(db, row.latest_job_id) if row.latest_job_id else None
    status = "failed" if job and job.status == "failed" else "processing" if job and job.status in {"queued", "running"} else row.status
    return {"id": row.id, "version": row.version, "original_filename": row.original_filename,
        "file_type": row.file_type, "size_bytes": row.size_bytes, "status": status,
        "security_status": "validated_unscanned", "job_id": row.latest_job_id,
        "failure_code": job.failure_code if job else None, "created_at": display_datetime(row.created_at)}


def detail(db, document_id, user_id):
    doc = owned(db, document_id, user_id)
    versions = store.versions(db, doc.id)
    return {"id": doc.id, "owner_id": doc.owner_id, "revision": doc.revision,
        "versions": [view_version(db, v) for v in versions],
        "jobs": [{"id": j.id, "status": j.status, "attempts": j.attempts, "failure_code": j.failure_code} for j in store.history(db, doc.id)]}


def listing(db, user_id, limit, offset):
    staff(db, user_id)
    rows, total = store.files(db, user_id, limit, offset)
    return {"items": [detail(db, row.id, user_id) for row in rows], "total": total, "limit": limit, "offset": offset,
        "configuration": {"embedding_configured": rag_providers.embedding_configured(get_settings()),
            "embedding_adapter_available": rag_providers.embedding_provider(get_settings()) is not None,
            "rerank_enabled": get_settings().rag_rerank_enabled}, "max_bytes": get_settings().rag_upload_max_bytes,
        "timezone": "Asia/Kuala_Lumpur"}


def enqueue(db, document, version, user_id, key):
    settings = get_settings()
    scope_key = hashlib.sha256(("library:" + key).encode()).hexdigest()
    existing = job_store.by_key(db, user_id, None, scope_key)
    if existing:
        if existing.task_type != "library.index" or existing.payload.get("version_id") != version.id:
            raise LibraryError(409, "Request key is reserved for another document/version")
        return existing
    active = job_store.get(db, version.latest_job_id) if version.latest_job_id else None
    if active and active.status in {"queued", "running"}: return active
    snapshot = IndexSnapshot(document_id=document.id, version_id=version.id, version=version.version,
        profile=rag_providers.profile(settings), limits={"kind": version.file_type, "max_bytes": settings.rag_upload_max_bytes,
            "max_pages": settings.resume_max_pages, "max_uncompressed": settings.resume_docx_max_uncompressed_bytes,
            "max_chars": settings.rag_max_text_chars, "max_chunks": settings.rag_max_chunks,
            "parse_timeout": settings.resume_validation_timeout_seconds})
    payload = snapshot.model_dump(mode="json")
    job, _ = job_store.insert_once(db, {"requested_by_id": user_id, "vacancy_id": None, "application_id": None,
        "task_type": "library.index", "payload": payload,
        "payload_hash": hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
        "idempotency_hash": scope_key, "max_attempts": settings.job_max_attempts, "attempts": 0,
        "status": "queued", "available_at": job_store.clock(db)})
    store.change(version, latest_job_id=job.id, active_index_job_id=None, status="processing")
    audit.job_event(db, job, "job.enqueued")
    return job


def upload(db, user_id, name, data, kind, key, document_id=None):
    staff(db, user_id, lock=True)  # Serialise new-file receipts, including concurrent replays.
    scope = str(document_id) if document_id else "new"
    previous = store.receipt(db, user_id, key)
    if previous:
        version = store.version(db, previous.version_id)
        if (version is None or previous.request_scope != scope or version.original_filename != name
                or version.file_type != kind or store.content(db, version.id) != data):
            raise LibraryError(409, "Upload key is reserved for another file")
        owned(db, version.document_id, user_id)
        return {**detail(db, version.document_id, user_id), "replayed": True}
    doc = owned(db, document_id, user_id, lock=True) if document_id else store.create_document(db, owner_id=user_id, revision=1)
    if document_id: store.change(doc, revision=doc.revision + 1)
    row = store.create_version(db, document_id=doc.id, version=doc.revision, original_filename=name,
        file_type=kind, size_bytes=len(data), uploaded_by=user_id, status="uploaded")
    store.create_content(db, version_id=row.id, file_bytes=data)
    store.create_receipt(db, owner_id=user_id, request_key=key, version_id=row.id, request_scope=scope)
    queued_job = enqueue(db, doc, row, user_id, "upload-"+key)
    audit.record(db, "library.uploaded", actor_id=user_id, job_id=queued_job.id)
    db.commit()
    return {**detail(db, doc.id, user_id), "replayed": False}


def reindex(db, document_id, user_id, key):
    doc = owned(db, document_id, user_id, lock=True)
    version = store.versions(db, doc.id)[0]
    job = enqueue(db, doc, version, user_id, "reindex-"+key)
    audit.record(db, "library.reindex_requested", actor_id=user_id, job_id=job.id)
    db.commit()
    return {"id": job.id, "status": job.status, "document_id": doc.id}


def archive(db, document_id, user_id):
    doc = owned(db, document_id, user_id, lock=True)
    store.change(doc, deleted_at=job_store.clock(db))
    audit.record(db, "library.archived", actor_id=user_id, job_id=store.versions(db, doc.id)[0].latest_job_id)
    db.commit()
    return {"archived": True, "id": document_id}


def selected_version(db, document_id, version_id, user_id):
    owned(db, document_id, user_id)
    row = store.version(db, version_id)
    if row is None or row.document_id != document_id: raise LibraryError(404, "Document version not found")
    return row


def download(db, document_id, version_id, user_id):
    row = selected_version(db, document_id, version_id, user_id)
    return store.content(db, row.id), document_service.MEDIA[row.file_type], {
        "Content-Disposition": f"attachment; filename=project.{row.file_type}; filename*=UTF-8''{quote(row.original_filename, safe='')}",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'"}


def preview(db, document_id, version_id, user_id):
    row = selected_version(db, document_id, version_id, user_id)
    index = store.index_for_job(db, row.latest_job_id) if row.latest_job_id else None
    return {"version_id": row.id, "status": view_version(db, row)["status"],
        "chunks": [{"id": c.id, "location": c.location, "page": c.page, "text": c.text,
            "start_char": c.start_char, "end_char": c.end_char, "token_count": c.token_count}
            for c in store.source_chunks(db, index.id)] if index else []}
