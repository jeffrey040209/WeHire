from app.crud import jobs as _persistence
from app.services import discovery, candidate_discovery, review, rag_indexing, drafting, salary, quality, assessments, disc_reports, disc_fit, job_ad_import, interview_prep, interview_questions
from app.services import recruitment_pipeline
"""Idempotent enqueue and fenced state transitions. No slow work inside transactions."""
from dataclasses import dataclass, field
from datetime import timedelta
import hashlib
import hmac
import json
import secrets


from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.core.security import aware, role_names
from app.crud import documents as document_store, jobs as store
from app.schemas.interview_questions import batches
# Module-qualified: these modules import jobs back (directly or via the task registry).
from app.services import audit, evidence, llm_calls, scorecards, questionnaires, matching, assistant
from app.workers import handlers


class JobError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def demo_allowed(settings):
    return settings.app_env in {"development", "test"} and settings.demo_jobs_enabled


def scope_valid(db, job):
    if job.task_type == "disc.explain":
        return disc_reports.scope_valid(db,job)
    if job.task_type == disc_fit.TASK:
        return disc_fit.scope_valid(db,job)
    if job.task_type == interview_prep.TASK:
        return interview_prep.scope_valid(db,job)
    if job.task_type == interview_questions.TASK:
        return interview_questions.scope_valid(db,job)
    if job.task_type == job_ad_import.TASK and not job_ad_import.scope_valid(db, job):
        return False
    user = store.user(db, job.requested_by_id)
    if user is None or not role_names(db, user.id).intersection({"hr", "hiring_manager"}):
        return False
    if job.task_type == "assistant.chat":
        return job.vacancy_id is None and job.application_id is None and assistant.store.conversation(db,job.payload.get('conversation_id'),user.id) is not None
    if job.task_type == "library.index":
        return job.vacancy_id is None and job.application_id is None and rag_indexing.store.document(db, job.payload.get("document_id"), user.id) is not None
    if job.task_type == "salary.market":
        return job.vacancy_id is None and job.application_id is None
    vacancy = store.scoped_vacancy(db, user.id, job.vacancy_id)
    # Indexing a read resume for the talent pool may run on an archived vacancy: its read resumes stay in the pool.
    return vacancy is not None and (vacancy.status != "archived" or job.task_type == "candidate.index") and (
        job.application_id is None or store.application(db, job.application_id, job.vacancy_id) is not None)


def enqueue(db, auth, request, idempotency_key):
    settings = get_settings()
    if not demo_allowed(settings):
        raise JobError(404, "Development jobs are disabled")
    vacancy = store.scoped_vacancy(db, auth.user.id, request.vacancy_id)
    if vacancy is None:
        raise JobError(404, "Vacancy not found")
    if vacancy.status == "archived":
        raise JobError(409, "Archived vacancies cannot receive jobs")
    if request.application_id is not None and store.application(db, request.application_id, vacancy.id) is None:
        raise JobError(404, "Application not found")
    fingerprint = digest(json.dumps(request.model_dump(), sort_keys=True, separators=(",", ":")))
    job, created = store.insert_once(db, {
        "requested_by_id": auth.user.id, "vacancy_id": vacancy.id, "application_id": request.application_id,
        "task_type": request.task_type, "payload": request.payload.model_dump(), "payload_hash": fingerprint,
        "idempotency_hash": digest(idempotency_key), "max_attempts": settings.job_max_attempts,
        "status": "queued", "attempts": 0, "available_at": store.clock(db),
    })
    if job.deleted_at is not None or job.payload_hash != fingerprint:
        raise JobError(409, "Idempotency key is reserved for a different or archived request")
    audit.job_event(db, job, "job.enqueued" if created else "job.enqueue_replayed")
    db.commit()
    return {"id": job.id, "status": job.status, "replayed": not created}


FAILURE_MESSAGES = {
    "discovery_disabled": "Candidate discovery is disabled; refresh after re-enabling it",
    "assessment_unavailable": "The uploaded assessment images are no longer available",
    "research_configuration": "Configure the server-side Tavily API key",
    "research_budget": "Research search allowance exhausted; no paid upgrade is performed",
    "research_temporary": "Search provider is temporarily unavailable or rate limited",
    "research_request": "Search provider rejected the request",
    "research_response": "Search response was invalid or exceeded limits",
    "research_interrupted": "Search call was interrupted; usage may be unknown",

    "draft_inputs_changed": "Draft inputs or project sources changed; generate a fresh proposal",
    "rag_inputs_unavailable": "Project document is unavailable",
    "rag_parse_failed": "Document text is unreadable, truncated or exceeds processing limits",
    "rag_invalid_vectors": "Embedding output has invalid dimensions or values",
    "rag_embedding_failed": "Embedding provider request failed",
    "demo_transient": "Temporary demonstration failure", "demo_failed": "Demonstration failed",
    "handler_unavailable": "Task handler is unavailable", "invalid_payload": "Task data failed validation",
    "lease_expired": "Worker lease expired", "scope_revoked": "Required access is no longer available",
    "task_timeout": "Task execution deadline exceeded", "worker_shutdown": "Worker shut down before completion",
    "llm_logging_failed": "LLM call accounting could not be persisted",
    "llm_call_conflict": "LLM call identity was already reserved",
    "execution_failed": "Task execution failed",
    "cancelled": "Stopped before an answer was ready",
    "provider_configuration": "Check the server-side Alibaba credentials, region and model configuration",
    "provider_request": "Alibaba rejected the model request; check the configured model/endpoint",
    "provider_temporary": "Alibaba is temporarily unavailable or rate limited",
    "invalid_model_output": "AI output failed schema/source validation; no automatic repair was attempted",
    "document_unavailable": "The original resume is no longer accessible",
    "parse_failed": "The original resume could not be parsed safely",
    "source_limit": "Resume text exceeds the bounded extraction limit; upload a shorter resume",
    "ocr_unavailable": "Vision OCR is disabled or unavailable for the configured model",
    "ocr_page_limit": "The resume exceeds the configured scanned-page processing limit",
    "render_failed": "A scanned PDF page could not be rendered safely",
    "unreadable_scan": "At least one page is blank or unreadable; request a readable resume",
    "no_source_text": "No readable resume source text was found",

}


def stored_result(job, result):
    if result is None or job.status != "succeeded":
        return None
    if job.task_type in {"scorecard.generate", "scorecard.revise", "resume.extract", "questionnaire.generate", "questionnaire.revise", "resume.match", "resume.recommend", "resume.validate", "vacancy.generate", "vacancy.revise", "interview.generate", "interview.revise", "salary.research", "salary.market", "assessment.interpret", "disc.explain"}:
        return handlers.TASKS[job.task_type].result_schema.model_validate(result.data).model_dump(mode="json")
    return result.data


def status(db, auth, identifier):
    job = store.get(db, identifier)
    if job is not None and job.task_type == "assistant.chat":
        return assistant.job_status(db,auth.user.id,identifier)
    if job is not None and job.task_type in {"library.index", "salary.market"}:
        if job.requested_by_id != auth.user.id or not scope_valid(db, job): raise JobError(404, "Job not found")
    elif job is None or store.scoped_vacancy(db, auth.user.id, job.vacancy_id) is None or (
        job.application_id is not None and store.application(db, job.application_id, job.vacancy_id) is None):
        raise JobError(404, "Job not found")
    if job.task_type in drafting.store.TASKS and not drafting.visible(db, job, auth.user.id):
        raise JobError(404, "Job not found")
    if job.task_type in discovery.TASKS and job.requested_by_id != auth.user.id:
        raise JobError(404, "Job not found")
    result = store.result(db, job.id)
    return {**llm_calls.summary(db, job.id),"id": job.id, "task_type": job.task_type, "vacancy_id": job.vacancy_id,
        "application_id": job.application_id, "status": job.status, "attempts": job.attempts,
        "max_attempts": job.max_attempts, "failure_code": job.failure_code,
        "failure_reason": FAILURE_MESSAGES.get(job.failure_code),
        "result": stored_result(job, result),
        **{k: display_datetime(getattr(job, k)) for k in ["available_at", "started_at", "completed_at", "created_at", "updated_at"]},
        "timezone": "Asia/Kuala_Lumpur", "audit_events": [
            {"id": event.id, "action": event.action, "actor_user_id": event.actor_user_id,
             "worker_id": event.worker_id, "from_state": event.from_state, "to_state": event.to_state,
             "attempt": event.attempt, "reason_code": event.reason_code, "created_at": display_datetime(event.created_at)}
            for event in store.events(db, job.id)]}


@dataclass(frozen=True)
class Lease:
    job_id: int
    worker_id: int
    attempt: int
    task_type: str
    payload: dict = field(repr=False)
    token: str = field(repr=False)
    deadline: object = field(repr=False)


def clear_lease(job):
    _persistence.assign_value(job, ('lease_token_hash', 'lease_expires_at', 'run_deadline_at'), None)


def owned(db, lease):
    job = store.get(db, lease.job_id, lock=True)
    current = store.clock(db)  # after lock acquisition
    valid = job is not None and job.status == "running" and job.worker_id == lease.worker_id and (
        job.attempts == lease.attempt and job.lease_token_hash is not None and
        hmac.compare_digest(job.lease_token_hash, digest(lease.token)) and
        aware(job.lease_expires_at) > current and aware(job.run_deadline_at) > current)
    return job if valid else None, current


def retry_or_fail(db, job, code, current, *, retry=True, diagnostic=None):
    if code not in FAILURE_MESSAGES:
        code = "execution_failed"
    before = job.status
    llm_calls.interrupt_open(db, job.id, job.attempts)
    if job.task_type in {"library.index", "candidate.index", "discovery.retrieve"}: rag_indexing.store.interrupt_calls(db, job.id, job.attempts)
    _persistence.assign_value(job, ('failure_code',), code)
    clear_lease(job)
    if retry and job.attempts < job.max_attempts:
        settings = get_settings()
        delay = min(settings.job_retry_base_seconds * 2 ** max(job.attempts - 1, 0), settings.job_retry_max_seconds)
        _persistence.assign_values(job, ('status', 'available_at'), ('queued', current + timedelta(seconds=delay)))
        action = "job.retry_scheduled"
    else:
        _persistence.assign_values(job, ('status', 'completed_at'), ('failed', current))
        action = "job.failed"
    audit.job_event(db, job, action, from_state=before, reason_code=code, diagnostic=diagnostic)
    if job.status == "failed" and job.task_type in discovery.TASKS:
        discovery.on_job(db, job)


def cancel(db, job):
    """Stop a queued or running job (row locked by the caller). The worker loses its lease at the
    next heartbeat and its fenced complete()/fail() then discard any late result."""
    if job.status not in {"queued", "running"}:
        return False
    retry_or_fail(db, job, "cancelled", store.clock(db), retry=False)
    return True


def succeed_existing(db, job, current):
    llm_calls.interrupt_open(db, job.id, job.attempts)
    if job.task_type in {"library.index", "candidate.index", "discovery.retrieve"}: rag_indexing.store.interrupt_calls(db, job.id, job.attempts)
    before = job.status
    _persistence.assign_values(job, ('status', 'completed_at', 'failure_code'), ('succeeded', current, None))
    clear_lease(job)
    audit.job_event(db, job, "job.succeeded", from_state=before)


def recover(db):
    recovered = 0
    for job in store.expired(db):
        current = store.clock(db)
        if aware(job.lease_expires_at) > current:
            continue
        audit.job_event(db, job, "job.lease_expired", from_state="running", reason_code="lease_expired")
        if store.result(db, job.id) is not None:
            succeed_existing(db, job, current)
        else:
            code = "task_timeout" if aware(job.run_deadline_at) <= current else "lease_expired"
            retry_or_fail(db, job, code, current)
        recovered += 1
    db.flush()
    return recovered


def runtime_seconds(job, settings):
    """How long one attempt may run: the configured limit, per batch for interview questions written in batches."""
    if job.task_type == interview_questions.TASK:
        count = (job.payload or {}).get("count")
        calls = batches(count) if isinstance(count, int) and count > 0 else 1
        return min(3600, settings.job_max_runtime_seconds * calls)
    return settings.job_max_runtime_seconds


def claim(db, worker_id):
    worker = store.worker(db, worker_id)
    if worker is None or worker.status != "running":
        return None
    job = store.next_due(db)
    if job is None:
        return None
    current = store.clock(db)
    if store.result(db, job.id) is not None:
        succeed_existing(db, job, current)
        db.flush()
        return None
    if not scope_valid(db, job):
        retry_or_fail(db, job, "scope_revoked", current, retry=False)
        db.flush()
        return None
    token = secrets.token_urlsafe(32)
    _persistence.assign_value(job, ('attempts',), job.attempts + 1)
    _persistence.assign_values(job, ('status', 'worker_id', 'lease_token_hash'), ('running', worker_id, digest(token)))
    settings = get_settings()
    _persistence.assign_value(job, ('run_deadline_at',), current + timedelta(seconds=runtime_seconds(job, settings)))
    _persistence.assign_value(job, ('lease_expires_at',), min(current + timedelta(seconds=settings.worker_lease_seconds), job.run_deadline_at))
    _persistence.assign_value(job, ('started_at',), job.started_at or current)
    _persistence.assign_value(job, ('completed_at',), None)
    audit.job_event(db, job, "job.started", from_state="queued")
    db.flush()
    return Lease(job.id, worker_id, job.attempts, job.task_type, dict(job.payload), token, job.run_deadline_at)


def progress_step(db, job):
    """Show the current attempt's timestamps. The job row retains its first start across retries."""
    queued_at, started_at = job.created_at, job.started_at
    queued = job.status == "queued"
    if job.attempts > 1 or (queued and job.attempts):
        events = store.events(db, job.id)
        retry_attempt = job.attempts if queued else job.attempts - 1
        queued_at = next((event.created_at for event in reversed(events)
            if event.action == "job.retry_scheduled" and event.attempt == retry_attempt), job.available_at)
        if not queued:
            started_at = next((event.created_at for event in reversed(events)
                if event.action == "job.started" and event.attempt == job.attempts), None)
    if queued:
        started_at = None
    step = {"stage": job.task_type, "status": job.status, "queued_at": aware(queued_at).isoformat(),
        "started_at": aware(started_at).isoformat() if started_at else None,
        "completed_at": aware(job.completed_at).isoformat() if job.completed_at else None}
    if job.started_at and job.started_at != started_at:
        step["first_started_at"] = aware(job.started_at).isoformat()
    return step


def heartbeat(db, lease, *, stopping=False):
    job, current = owned(db, lease)
    if job is None:
        return False
    if not store.touch_worker(db, lease.worker_id, stopping=stopping):
        return False
    _persistence.assign_value(job, ('lease_expires_at',), min(current + timedelta(seconds=get_settings().worker_lease_seconds), aware(job.run_deadline_at)))
    return True


def complete(db, lease, data):
    if lease.task_type == "library.index":
        candidate = store.get(db, lease.job_id)
        if candidate is not None: rag_indexing.store.document(db, candidate.payload["document_id"], candidate.requested_by_id, lock=True)
    if lease.task_type in {"discovery.retrieve", "discovery.evaluate", "candidate.index", "scorecard.generate", "scorecard.revise", "resume.extract", "questionnaire.generate", "questionnaire.revise", "resume.match", "resume.compare", "resume.recommend", "resume.validate", "vacancy.generate", "vacancy.revise", "interview.generate", "interview.revise", "salary.research", "assessment.interpret", "disc.explain"}:
        # Global order is vacancy -> job (enqueue/apply use the same order).
        # Re-evaluate the lease using database time AFTER acquiring both locks.
        candidate = store.get(db, lease.job_id)
        if candidate is not None:
            _persistence.lock_job_vacancy(db, candidate)
    if lease.task_type in {"candidate.index", "resume.extract", "resume.match", "resume.compare", "resume.recommend", "resume.validate", "assessment.interpret", "disc.explain", "disc.fit"}:
        candidate = store.get(db, lease.job_id)
        if candidate is not None:document_store.application(db,candidate.application_id,lock=True)
    if lease.task_type in drafting.store.TASKS:
        candidate = store.get(db, lease.job_id)
        if candidate is not None:
            drafting.lock_sources(db, candidate)
    job, current = owned(db, lease)
    if job is None:
        return False
    if not scope_valid(db, job):
        retry_or_fail(db, job, "scope_revoked", current, retry=False)
        return False
    definition = handlers.TASKS.get(job.task_type)
    if definition is None:
        retry_or_fail(db, job, "handler_unavailable", current, retry=False)
        return False
    validated = definition.result_schema.model_validate(data).model_dump(mode="json")
    if job.task_type in {"scorecard.generate", "scorecard.revise"}:
        validated = scorecards.finish(db, job, validated)
    if job.task_type in discovery.TASKS:
        validated = discovery.finish(db, job, validated)
    if job.task_type == "candidate.index":
        validated = candidate_discovery.finish(db, job, validated)
    if job.task_type == "resume.extract":
        validated = evidence.finish(db, job, validated)
    if job.task_type in {"questionnaire.generate", "questionnaire.revise"}:
        validated = questionnaires.finish(db, job, validated)
    if job.task_type == "resume.match":
        validated = matching.finish(db, job, validated)
    if job.task_type == "resume.compare":
        validated = matching.finish_comparison(db, job, validated)
    if job.task_type == "resume.recommend":
        validated = review.finish(db,job,validated)
    if job.task_type == "resume.validate":
        validated = quality.finish(db,job,validated)
    if job.task_type == "library.index":
        validated = rag_indexing.finish(db, job, validated)
    if job.task_type == "disc.explain":
        validated = disc_reports.finish(db,job,validated)
    if job.task_type == disc_fit.TASK:
        validated = disc_fit.finish(db,job,validated)
    if job.task_type == interview_prep.TASK:
        validated = interview_prep.finish(db,job,validated)
    if job.task_type == interview_questions.TASK:
        validated = interview_questions.finish(db,job,validated)
    if job.task_type == job_ad_import.TASK:
        validated = job_ad_import.finish(db, job, validated)
    if job.task_type == "assessment.interpret":
        validated = assessments.finish(db,job,validated)
    if job.task_type == "assistant.chat":
        validated = assistant.finish(db,job,validated)
    if job.task_type == "salary.research":
        validated = salary.finish(db, job, validated)
    if job.task_type == "salary.market":
        validated = salary.finish_market(db, job, validated)
    if job.task_type in drafting.store.TASKS:
        validated = drafting.finish(db, job, validated)
    if store.result(db, job.id) is None:
        store.add_result(db, job.id, validated)
    succeed_existing(db, job, current)
    db.flush()
    if job.task_type in discovery.TASKS: discovery.on_job(db, job)
    elif job.task_type not in {"library.index","assistant.chat","salary.market","candidate.index","disc.explain","disc.fit",job_ad_import.TASK}: recruitment_pipeline.on_job(db,job)
    # Caller commits result, terminal status and audit event in the SAME transaction.
    db.flush()
    return True


def fail(db, lease, code, *, retry=True, diagnostic=None):
    job, current = owned(db, lease)
    if job is None:
        return False
    retry_or_fail(db, job, code, current, retry=retry, diagnostic=diagnostic)
    return True
