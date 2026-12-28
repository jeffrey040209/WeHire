"""Project documents for AI drafting: the vacancy's Knowledge Base.

Every Knowledge Base file that has been read with the current embedding setup is used when AI drafts the
role description or the scorecard; files still being read, or that could not be read, are left out. A
drafting job freezes the exact versions and indexes it may search. Removing one of those files from the
Knowledge Base, or uploading a newer version, makes the job's result stale; adding another file does not.

Jobs from before the Knowledge Base froze private, per-person document picks (`shared` false). Those picks
are retired, so such a job is stale and is never searched.
"""
from sqlalchemy import func, select

from app.core.config import get_settings
from app.crud import jobs as job_store, library as library_store
from app.models import LibraryDocument, VacancyConfiguration, VacancyKnowledgeDocument
from app.models.drafting import VacancyDraftApplication
from app.models.scorecard import ScorecardApplication
from app.models.workflow import ProcessingJob
from app.schemas.library import RetrievalRequest
from app.schemas.vacancy_context import ContextSnapshot, FrozenSource
from app.services import library, project_retrieval, rag_providers

QUERY_LIMIT = 4000
# The AI drafts a version can save, with the receipts that record a saved one.
PARTS = (("description", VacancyDraftApplication, ("vacancy.generate", "vacancy.revise")),
         ("scorecard", ScorecardApplication, ("scorecard.generate", "scorecard.revise")))


class ContextError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


def sources(db, vacancy_id):
    """The vacancy's Knowledge Base files a draft can search now, oldest first, as frozen sources."""
    profile = rag_providers.profile(get_settings())
    found = []
    rows = db.scalars(select(VacancyKnowledgeDocument).where(VacancyKnowledgeDocument.vacancy_id == vacancy_id)
                      .order_by(VacancyKnowledgeDocument.id))
    for row in rows:
        versions = library_store.versions(db, row.document_id) if db.get(LibraryDocument, row.document_id) else []
        version = versions[0] if versions else None
        if version is None or not version.active_index_job_id or library.view_version(db, version)["status"] != "ready":
            continue
        index = library_store.index_for_job(db, version.active_index_job_id)
        if index is None or index.profile != profile:
            continue
        found.append(FrozenSource(selection_id=row.id, document_id=row.document_id, version_id=version.id,
                                  index_job_id=version.active_index_job_id))
    return found


def _applied_job(db, receipts, record):
    """The job behind the latest AI draft saved on this version or, since a new version carries the saved work
    over, on an earlier one; None when that work was never drafted by AI."""
    return db.scalar(select(receipts.job_id).join(VacancyConfiguration, VacancyConfiguration.id == receipts.configuration_id)
        .where(VacancyConfiguration.vacancy_id == record.vacancy_id, VacancyConfiguration.version <= record.version)
        .order_by(VacancyConfiguration.version.desc(), receipts.applied_revision.desc(), receipts.id.desc()).limit(1))


def _read(job):
    """The (document, version) pairs a drafting job searched; none for jobs from before the Knowledge Base."""
    frozen = (job.payload or {}).get("context") or {} if job else {}
    return {(s["document_id"], s["version_id"]) for s in frozen.get("sources", [])} if frozen.get("shared") else set()


def pending(db, record):
    """Per part, the newest AI draft of this version that finished but was never saved, or None.

    A draft counts until a later one is saved: the description is saved by keeping it and saving the role brief,
    the scorecard by applying it. Approving the version without saving it keeps the older wording."""
    found = {}
    for part, receipts, tasks in PARTS:
        job = _latest(db, record, tasks, ("succeeded",))
        saved = db.scalar(select(func.max(receipts.job_id)).where(receipts.configuration_id == record.id))
        found[part] = job if job is not None and (saved is None or job.id > saved) else None
    return found


def _latest(db, record, tasks, statuses):
    """This version's newest drafting job of the given tasks and statuses."""
    return db.scalar(select(ProcessingJob).where(ProcessingJob.vacancy_id == record.vacancy_id,
        ProcessingJob.payload["configuration_id"].as_integer() == record.id, ProcessingJob.task_type.in_(tasks),
        ProcessingJob.status.in_(statuses)).order_by(ProcessingJob.id.desc()).limit(1))


def unused(db, record):
    """Ready Knowledge Base files the saved AI description and scorecard did not read, so staff can be reminded
    to draft again. A part is None when it was never drafted by AI (nothing to remind about), otherwise the
    files added, or replaced with a newer version, after it was drafted (`unread`); `waiting`: the id of an
    unsaved draft of this version that read all of them, so staff only need to save it; `running`: a new draft
    is being written. The description also carries the short brief it was drafted from (to draft again) and
    `then_scorecard`: its new draft regenerates the scorecard once saved. Drafts from before the Knowledge
    Base read none of its files."""
    ready = sources(db, record.vacancy_id)
    names = {}
    for source in ready:
        version = library_store.version(db, source.version_id)
        names[source.selection_id] = version.original_filename if version else "File"
    unsaved = pending(db, record)
    result = {}
    for part, receipts, tasks in PARTS:
        job_id = _applied_job(db, receipts, record)
        if job_id is None:
            result[part] = None
            continue
        applied = job_store.get(db, job_id)
        read = _read(applied)
        unread = [s for s in ready if (s.document_id, s.version_id) not in read]
        draft = unsaved[part]
        covered = draft is not None and unread and {(s.document_id, s.version_id) for s in unread} <= _read(draft)
        running = _latest(db, record, tasks, ("queued", "running"))
        result[part] = {"unread": [{"id": s.selection_id, "title": names[s.selection_id]} for s in unread],
                        "waiting": draft.id if covered else None, "running": running is not None}
        if part == "description":
            newest = running or (draft if covered else None)
            result[part] |= {"short_brief": (applied.payload or {}).get("short_brief", "") if applied else "",
                             "then_scorecard": bool(newest and newest.payload.get("then_scorecard"))}
    return result


def retrieval_query(record):
    """Role details only, in a stable order; bounded to the retrieval request limit."""
    parts = [("Role", record.title), ("Seniority", record.seniority),
        ("Employment type", (record.employment_type or "").replace("_", " ")), ("Location", record.location),
        ("Role brief", record.jd), ("Responsibilities", record.responsibilities)]
    query = "\n".join(f"{label}: {' '.join(value.split())}" for label, value in parts if value and value.strip())
    return query[:QUERY_LIMIT].rstrip() or record.title


def snapshot(db, vacancy, record, user_id):
    """Freeze the Knowledge Base files a drafting job may search; none is fine (the brief alone)."""
    return ContextSnapshot(configuration_id=record.id, configuration_revision=record.revision,
        query=retrieval_query(record), sources=sources(db, vacancy.id), shared=True)


def changed_sources(db, frozen: ContextSnapshot, vacancy_id):
    """Why the frozen files can no longer be searched as they were; empty when they all still can."""
    if not frozen.sources:
        return []
    if not frozen.shared:
        return ["selection_changed"]
    now = {source.selection_id: source for source in sources(db, vacancy_id)}
    found = []
    for source in frozen.sources:
        current = now.get(source.selection_id)
        if current is None:
            found.append("source_unavailable")
        elif (current.document_id, current.version_id, current.index_job_id) != (source.document_id, source.version_id, source.index_job_id):
            found.append("source_changed")
    return sorted(set(found))


def problems(db, frozen: ContextSnapshot, record, user_id):
    """Reasons a role-description draft built from `frozen` must not be applied; empty when still current."""
    found = []
    if record.id != frozen.configuration_id or record.revision != frozen.configuration_revision or record.status != "draft":
        found.append("configuration_changed")
    return sorted(set(found + changed_sources(db, frozen, record.vacancy_id)))


def retrieve(db, frozen: ContextSnapshot, record, user_id, *, context=None):
    """Search only the frozen files, as the requester on this vacancy; reject anything outside the snapshot."""
    if not frozen.sources:
        return {"items": [], "context_tokens": 0}
    stale = changed_sources(db, frozen, record.vacancy_id)
    if stale:
        raise ContextError(409, "Knowledge Base changed: " + ", ".join(stale))
    try:
        result = project_retrieval.retrieve(db, user_id, RetrievalRequest(
            document_ids=[source.document_id for source in frozen.sources], query=frozen.query),
            context=context, vacancy_id=record.vacancy_id)
    except library.LibraryError as error:
        raise ContextError(error.status, error.detail) from None
    allowed = {source.version_id for source in frozen.sources}
    if any(item["version_id"] not in allowed for item in result["items"]):
        raise ContextError(409, "Retrieved passages do not match the frozen document versions")
    return result
