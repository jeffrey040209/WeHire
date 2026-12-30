"""Fixed scores and separately queued DISC commentary; reads never enqueue paid work."""
from app.services import ai_models
from app.agents.model_client import configured
from app.agents import disc_profile
from app.core.config import get_settings
from app.core.security import role_names
from app.crud import disc as store, documents as document_store, jobs as job_store, vacancies as vacancy_store
from app.schemas.disc_report import DiscReportSnapshot, DiscReportResult
from app.services import disc_scoring, jobs, audit


def ensure_report(db, submission):
    report = store.report(db, submission.id)
    if report is None:
        report = store.add_report(db, submission_id=submission.id, mapping=disc_scoring.mapping(),
            scores=disc_scoring.calculate(submission.answers, submission.questionnaire), job_id=None, commentary=None)
    return report


def scope_valid(db, job):
    user = job_store.user(db, job.requested_by_id)
    application = document_store.application(db, job.application_id)
    submission = store.submission(db, job.application_id)
    vacancy = document_store.vacancy_for_application(db, application) if application else None
    report = store.report(db,submission.id) if submission else None
    if not (user and application and submission and vacancy
        and vacancy.status=="approved" and application.vacancy_id==job.vacancy_id
        and submission.id==job.payload.get("submission_id") and submission.configuration_id==job.payload.get("configuration_id")
        and report and report.job_id==job.id and report.scores==job.payload.get("scores")):
        return False
    roles = role_names(db, user.id)
    if application.candidate_user_id is None:
        return bool(vacancy.is_external and submission.submitted_by is None
                    and roles.intersection({"hr", "hiring_manager"})
                    and job_store.scoped_vacancy(db, user.id, vacancy.id))
    return roles == {"candidate"} and application.candidate_user_id == user.id and submission.submitted_by == user.id


def enqueue(db, application, submission, key, *, automatic=False, staff_requester_id=None):
    report = ensure_report(db, submission)
    existing = job_store.get(db, report.job_id) if report.job_id else None
    if report.commentary is not None or (existing and existing.status in {"queued","running"}):
        return report
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        if automatic:
            return report
        raise jobs.JobError(503, "AI commentary is unavailable until the model is configured")
    config = vacancy_store.configuration(db, application.vacancy_id, submission.configuration_id)
    snapshot = DiscReportSnapshot(submission_id=submission.id, application_id=application.id,
        configuration_id=submission.configuration_id, source_revision=config.revision,
        method_id=report.scores["method_id"], scores=report.scores,
        model=settings.llm_model, base_url=settings.llm_base_url, temperature=settings.llm_temperature,
        max_tokens=min(settings.llm_max_tokens,3000), timeout_seconds=settings.scorecard_timeout_seconds)
    requester_id = staff_requester_id if staff_requester_id is not None else submission.submitted_by
    job, created = job_store.insert_once(db, dict(requested_by_id=requester_id,
        vacancy_id=application.vacancy_id, application_id=application.id, task_type="disc.explain",
        payload=snapshot.model_dump(mode="json"), payload_hash=jobs.digest(snapshot.model_dump_json()),
        idempotency_hash=jobs.digest(f"disc:{submission.id}:{key}"), status="queued", attempts=0,
        max_attempts=min(settings.job_max_attempts,2), available_at=job_store.clock(db)))
    if job.deleted_at is not None or job.task_type!="disc.explain" or job.payload!=snapshot.model_dump(mode="json"):
        raise jobs.JobError(409, "DISC commentary key belongs to different work")
    store.set_job(report,job.id)
    if created:
        audit.job_event(db,job,"job.enqueued")
    return report


def describe(db, submission):
    report = store.report(db, submission.id)
    # Older response-only submissions get a deterministic read-only score preview.
    scores = report.scores if report else disc_scoring.calculate(submission.answers,submission.questionnaire)
    job = job_store.get(db,report.job_id) if report and report.job_id else None
    return {"scores":scores,"scoring_status":"custom_method", "commentary":report.commentary if report else None,
        "commentary_available":configured(get_settings()),
        "report_job": {"id":job.id,"status":job.status,"failure_reason":jobs.FAILURE_MESSAGES.get(job.failure_code)} if job else None}


def process(context, snapshot):
    context.check()
    return disc_profile.run(context,snapshot)


def finish(db, job, raw):
    snapshot = DiscReportSnapshot.model_validate(job.payload)
    result = DiscReportResult.model_validate(raw)
    submission = store.submission(db,job.application_id)
    report = store.report(db,snapshot.submission_id)
    if not submission or not report or submission.id!=snapshot.submission_id or report.job_id!=job.id:
        raise ValueError("DISC report scope mismatch")
    if result.submission_id!=snapshot.submission_id or result.method_id!=snapshot.method_id or snapshot.scores!=report.scores:
        raise ValueError("DISC report provenance mismatch")
    commentary = disc_profile.validate_commentary(result.commentary).model_dump(mode="json")
    if report.commentary is not None and report.commentary!=commentary:
        raise ValueError("Conflicting DISC commentary")
    store.save_commentary(report,commentary)
    return result.model_dump(mode="json")
