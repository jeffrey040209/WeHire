"""Optional project-document context for vacancy drafts.

Selections reference private library documents. Only the document owner can see file details,
retrieve from it or re-pin it; other assigned staff see a redacted entry and may only remove it.
Selections pin an exact version and never follow newer uploads automatically.
"""
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import library as library_store
from app.crud import vacancy_context as store
from app.schemas.library import RetrievalRequest
from app.schemas.vacancy_context import ContextSnapshot, FrozenSource
from app.services import audit, library, project_retrieval, rag_providers

MAX_SELECTIONS = 20
QUERY_LIMIT = 4000
# Drafting is available through the existing chat provider and PostgreSQL worker.
DRAFTING_AVAILABLE = True
STATE_MESSAGES = {
    "ready": "Indexed and ready for drafting.",
    "processing": "Indexing is in progress.",
    "failed": "Indexing failed. Retry indexing or remove this document.",
    "needs_ocr": "Scanned pages need OCR, which is not supported yet. Remove it or upload a text-based file.",
    "awaiting_configuration": "Waiting for the embedding model to be configured.",
    "reindex_required": "Indexed with an older embedding setup. Retry indexing.",
    "outdated": "A newer version was uploaded. Use the latest version or keep the pinned one out of drafting.",
    "unavailable": "This document was archived or is no longer accessible.",
    "private": "Private document selected by another staff member. Only they can use it for drafting.",
}


class ContextError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


def draft_only(vacancy, record):
    if vacancy.status == "archived":
        raise ContextError(409, "Archived vacancies are read-only")
    if record.status != "draft":
        raise ContextError(409, "Approved versions are immutable; create a new draft to change project context")


def owned_document(db, document_id, user_id):
    try:
        return library.owned(db, document_id, user_id)
    except library.LibraryError as error:
        raise ContextError(error.status, error.detail) from None


def resolve(db, row, user_id, profile):
    """Current state of one selection for its owner. Never substitutes another version."""
    document = library_store.document(db, row.document_id, user_id)
    pinned = library_store.version(db, row.version_id)
    if document is None or pinned is None or pinned.document_id != row.document_id:
        return "unavailable", pinned, None
    latest = library_store.versions(db, document.id)[0]
    if latest.id != pinned.id:
        return "outdated", pinned, latest
    status = library.view_version(db, pinned)["status"]
    if status == "ready":
        index = library_store.index_for_job(db, pinned.active_index_job_id) if pinned.active_index_job_id else None
        return ("ready" if index is not None and index.profile == profile else "reindex_required"), pinned, latest
    return ("processing" if status in {"uploaded", "processing"} else status if status in STATE_MESSAGES else "failed"), pinned, latest


def view(db, row, user_id, profile):
    base = {"id": row.id, "selected_at": display_datetime(row.created_at)}
    if row.selected_by != user_id:
        return {**base, "owned": False, "state": "private", "message": STATE_MESSAGES["private"]}
    state, pinned, latest = resolve(db, row, user_id, profile)
    details = library.view_version(db, pinned) if pinned is not None and state != "unavailable" else None
    return {**base, "owned": True, "state": state, "message": STATE_MESSAGES[state], "document_id": row.document_id,
        "version_id": row.version_id, "version": pinned.version if pinned else None,
        "filename": pinned.original_filename if pinned and state != "unavailable" else None,
        "file_type": pinned.file_type if pinned and state != "unavailable" else None,
        "size_bytes": pinned.size_bytes if pinned and state != "unavailable" else None,
        "failure_code": details["failure_code"] if details else None,
        "latest_version": latest.version if state == "outdated" else None}


def readiness(items):
    blocking = [item for item in items if item["state"] != "ready"]
    return {"available": DRAFTING_AVAILABLE, "inputs_ready": not blocking,
        "mode": "documents" if items else "brief_only", "blocking_selection_ids": [item["id"] for item in blocking],
        "dependency": None if DRAFTING_AVAILABLE else "vacancy_drafting_agent_not_implemented"}


def listing(db, vacancy, record, user_id):
    profile = rag_providers.profile(get_settings())
    items = [view(db, row, user_id, profile) for row in store.active(db, record.id)]
    return {"configuration_id": record.id, "editable": vacancy.status != "archived" and record.status == "draft",
        "max_selections": MAX_SELECTIONS, "items": items, "drafting": readiness(items)}


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ContextError(409, "Project context changed concurrently; reload and try again") from None


def select(db, vacancy, record, document_id, user_id):
    draft_only(vacancy, record)
    document = owned_document(db, document_id, user_id)
    if store.active_for_document(db, record.id, document.id) is None:  # Re-selecting is a no-op replay.
        if store.count(db, record.id) >= MAX_SELECTIONS:
            raise ContextError(409, f"Select at most {MAX_SELECTIONS} project documents")
        latest = library_store.versions(db, document.id)[0]
        store.create(db, configuration_id=record.id, document_id=document.id, version_id=latest.id, selected_by=user_id)
        audit.record(db, "vacancy.context_selected", actor_id=user_id, vacancy_id=vacancy.id, configuration_id=record.id)
        commit(db)
    return listing(db, vacancy, record, user_id)


def remove(db, vacancy, record, selection_id, user_id):
    """Any assigned staff member may remove a selection; this never archives the document."""
    draft_only(vacancy, record)
    row = store.selection(db, record.id, selection_id, include_removed=True)
    if row is None:
        raise ContextError(404, "Project context selection not found")
    if row.deleted_at is None:  # Removing an already removed selection is an idempotent replay.
        store.remove(row, user_id)
        audit.record(db, "vacancy.context_removed", actor_id=user_id, vacancy_id=vacancy.id, configuration_id=record.id)
        commit(db)
    return listing(db, vacancy, record, user_id)


def use_latest(db, vacancy, record, selection_id, user_id):
    """Owner explicitly re-pins an outdated selection; history keeps the earlier selection row."""
    draft_only(vacancy, record)
    row = store.selection(db, record.id, selection_id)
    if row is None or row.selected_by != user_id:
        raise ContextError(404, "Project context selection not found")
    document = owned_document(db, row.document_id, user_id)
    latest = library_store.versions(db, document.id)[0]
    if latest.id != row.version_id:
        store.remove(row, user_id)
        db.flush()
        store.create(db, configuration_id=record.id, document_id=document.id, version_id=latest.id, selected_by=user_id)
        audit.record(db, "vacancy.context_repinned", actor_id=user_id, vacancy_id=vacancy.id, configuration_id=record.id)
        commit(db)
    return listing(db, vacancy, record, user_id)


def retrieval_query(record):
    """Role details only, in a stable order; bounded to the retrieval request limit."""
    parts = [("Role", record.title), ("Seniority", record.seniority),
        ("Employment type", (record.employment_type or "").replace("_", " ")), ("Location", record.location),
        ("Role brief", record.jd), ("Responsibilities", record.responsibilities)]
    query = "\n".join(f"{label}: {' '.join(value.split())}" for label, value in parts if value and value.strip())
    return query[:QUERY_LIMIT].rstrip() or record.title


def snapshot(db, vacancy, record, user_id):
    """Freeze exact sources for a drafting job. Every selection must be the requester's and ready."""
    draft_only(vacancy, record)
    profile = rag_providers.profile(get_settings())
    sources = []
    for row in store.active(db, record.id):
        if row.selected_by != user_id:
            raise ContextError(409, "Project context includes another staff member's private documents; remove them to draft")
        state, pinned, _ = resolve(db, row, user_id, profile)
        if state != "ready":
            raise ContextError(409, "Every selected project document must be indexed and ready; remove or retry the others")
        sources.append(FrozenSource(selection_id=row.id, document_id=row.document_id,
            version_id=pinned.id, index_job_id=pinned.active_index_job_id))
    return ContextSnapshot(configuration_id=record.id, configuration_revision=record.revision,
        query=retrieval_query(record), sources=sources)


def problems(db, frozen: ContextSnapshot, record, user_id):
    """Reasons a result built from `frozen` must not be applied; empty when still current."""
    found = []
    if record.id != frozen.configuration_id or record.revision != frozen.configuration_revision or record.status != "draft":
        found.append("configuration_changed")
    if sorted(row.id for row in store.active(db, record.id)) != sorted(source.selection_id for source in frozen.sources):
        found.append("selection_changed")
    profile = rag_providers.profile(get_settings())
    for source in frozen.sources:
        row = store.selection(db, record.id, source.selection_id)
        if row is None or row.selected_by != user_id or row.version_id != source.version_id:
            found.append("selection_changed")
            continue
        state, pinned, _ = resolve(db, row, user_id, profile)
        if state == "unavailable":
            found.append("source_unavailable")
        elif state != "ready" or pinned.active_index_job_id != source.index_job_id:
            found.append("source_changed")
    return sorted(set(found))


def retrieve(db, frozen: ContextSnapshot, record, user_id, *, context=None):
    """Search only the frozen sources, as the requester; reject anything outside the snapshot."""
    if not frozen.sources:
        return {"items": [], "context_tokens": 0}
    stale = problems(db, frozen, record, user_id)
    if stale:
        raise ContextError(409, "Project context changed: " + ", ".join(stale))
    try:
        result = project_retrieval.retrieve(db, user_id, RetrievalRequest(
            document_ids=[source.document_id for source in frozen.sources], query=frozen.query), context=context)
    except library.LibraryError as error:
        raise ContextError(error.status, error.detail) from None
    allowed = {source.version_id for source in frozen.sources}
    if any(item["version_id"] not in allowed for item in result["items"]):
        raise ContextError(409, "Retrieved passages do not match the frozen document versions")
    return result
