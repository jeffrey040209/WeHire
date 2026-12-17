"""Staff-only DISC role fit. One DISC result counts for every role applied to within six months, so the
fit is read per application, against that application's pinned role. Reads never enqueue paid work."""
from app.agents import disc_fit
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.security import role_names
from app.crud import disc as store, documents as document_store, jobs as job_store
from app.schemas.disc_fit import DiscFitResult, DiscFitSnapshot, RoleBrief
from app.services import application_context, application_policy, audit, disc_reports, jobs

TASK = "disc.fit"


def role_brief(config):
    cut = lambda text, limit: (text or "")[:limit]
    return RoleBrief(title=config.title, seniority=config.seniority or "", employment_type=config.employment_type or "",
        work_mode=config.work_mode or "", jd=cut(config.jd, 8000), responsibilities=cut(config.responsibilities, 8000))


def enqueue(db, application, requester_id, key, *, automatic=False):
    """Queue the fit for the DISC result that counts for this application. Automatic callers skip quietly when
    anything is missing; staff get the reason. Returns the fit row, or None when nothing could be queued."""
    def refuse(status, detail):
        if automatic:
            return None
        raise jobs.JobError(status, detail)
    if application.candidate_user_id is None:
        return refuse(409, "Role fit needs a candidate's own DISC result")
    submission = application_policy.result(db, application, "disc")
    if submission is None:
        return refuse(409, "The candidate has not completed the DISC questionnaire for this application")
    config = application_context.pinned(db, application)
    if config is None:
        return refuse(409, "This application has no role details to compare against")
    row = store.role_fit(db, application.id, submission.id)
    existing = job_store.get(db, row.job_id) if row and row.job_id else None
    if row and (row.fit is not None or (existing and existing.status in {"queued", "running"})):
        return row
    settings = get_settings()
    if not configured(settings):
        return refuse(503, "AI analysis is unavailable until the model is configured")
    report = disc_reports.ensure_report(db, submission)
    snapshot = DiscFitSnapshot(application_id=application.id, submission_id=submission.id, configuration_id=config.id,
        source_revision=config.revision, method_id=report.scores["method_id"], scores=report.scores, role=role_brief(config),
        model=settings.llm_model, base_url=settings.llm_base_url, temperature=settings.llm_temperature,
        max_tokens=min(settings.llm_max_tokens, 3000), timeout_seconds=settings.scorecard_timeout_seconds)
    payload = snapshot.model_dump(mode="json")
    job, created = job_store.insert_once(db, dict(requested_by_id=requester_id, vacancy_id=application.vacancy_id,
        application_id=application.id, task_type=TASK, payload=payload, payload_hash=jobs.digest(snapshot.model_dump_json()),
        idempotency_hash=jobs.digest(f"disc-fit:{application.id}:{submission.id}:{key}"), status="queued", attempts=0,
        max_attempts=min(settings.job_max_attempts, 2), available_at=job_store.clock(db)))
    if job.deleted_at is not None or job.task_type != TASK or job.payload != payload:
        raise jobs.JobError(409, "Role fit key belongs to different work")
    if row is None:
        row = store.add_role_fit(db, application_id=application.id, submission_id=submission.id,
            configuration_id=config.id, job_id=job.id, fit=None)
    else:
        row.job_id = job.id
    if created:
        audit.job_event(db, job, "job.enqueued")
    return row


def scope_valid(db, job):
    """Requested by the candidate (automatic) or by staff assigned to the vacancy; the DISC result must still count."""
    user = job_store.user(db, job.requested_by_id)
    application = document_store.application(db, job.application_id)
    if user is None or application is None or application.vacancy_id != job.vacancy_id:
        return False
    submission = application_policy.result(db, application, "disc")
    row = store.role_fit(db, application.id, submission.id) if submission else None
    if not submission or submission.id != job.payload.get("submission_id") or not row or row.job_id != job.id:
        return False
    roles = role_names(db, user.id)
    if roles == {"candidate"}:
        vacancy = document_store.vacancy_for_application(db, application)
        return application.candidate_user_id == user.id and vacancy is not None and vacancy.status == "approved"
    if not roles.intersection({"hr", "hiring_manager"}):
        return False
    vacancy = job_store.scoped_vacancy(db, user.id, job.vacancy_id)
    return vacancy is not None and vacancy.status != "archived"


def describe(db, application):
    """Staff read model: the saved fit for the DISC result that counts now, plus job state."""
    submission = application_policy.result(db, application, "disc") if application.candidate_user_id else None
    if submission is None:
        return None
    row = store.role_fit(db, application.id, submission.id)
    job = job_store.get(db, row.job_id) if row and row.job_id else None
    config = application_context.pinned(db, application)
    return {"role_title": config.title if config else None, "fit": row.fit if row else None,
        "available": configured(get_settings()),
        "job": {"id": job.id, "status": job.status, "failure_reason": jobs.FAILURE_MESSAGES.get(job.failure_code)} if job else None}


def process(context, snapshot):
    context.check()
    return disc_fit.run(context, snapshot)


def finish(db, job, raw):
    snapshot = DiscFitSnapshot.model_validate(job.payload)
    result = DiscFitResult.model_validate(raw)
    row = store.role_fit(db, snapshot.application_id, snapshot.submission_id)
    if row is None or row.job_id != job.id or job.application_id != snapshot.application_id:
        raise ValueError("DISC role fit scope mismatch")
    if result.application_id != snapshot.application_id or result.submission_id != snapshot.submission_id:
        raise ValueError("DISC role fit provenance mismatch")
    fit = disc_fit.validate_fit(result.fit).model_dump(mode="json")
    if row.fit is not None and row.fit != fit:
        raise ValueError("Conflicting DISC role fit")
    row.fit = fit
    return result.model_dump(mode="json")
