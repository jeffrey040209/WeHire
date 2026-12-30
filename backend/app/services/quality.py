"""Screening quality validation: deterministic drift checks, one bounded model review, one bounded rerun.

Contradictions between candidate answers and the resume send the application to HR
(requirement_check); fixable model errors trigger at most one automatic rerun in the pipeline;
anything still critical afterwards is left for manual review.
"""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from app.services import ai_models
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import quality as store, review as review_store, jobs as job_store, documents as document_store, vacancies as vacancy_store
from app.schemas.quality import QualitySnapshot, QualityResult, QualityIssue, validate_quality, verdict, rerun_target, contradicted  # noqa: F401
from pydantic import ValidationError
from app.schemas.review import RecommendationSnapshot
from app.services import audit, documents, jobs, recruitment_pipeline, review, vacancies


def issue(kind, severity, summary):
    return QualityIssue(kind=kind, severity=severity, summary=summary)


def checks(db, user_id, vacancy_id, row, frozen):
    """Code-owned configuration and input drift checks; no model involved."""
    found = []
    mandatory = review.eligibility_context(db, row.application_id, user_id)
    config = vacancy_store.configuration(db, vacancy_id, frozen.configuration_id)
    if config is None or config.status != "approved" or config.revision != frozen.source_revision:
        found.append(issue("version_mismatch", "critical", "The approved role configuration changed after screening."))
    if mandatory["configuration_id"] != frozen.configuration_id or mandatory["resume_configuration_mismatch"]:
        found.append(issue("version_mismatch", "critical", "The resume, answers and screening use different role configurations."))
    elif review.outdated(db, row, user_id):
        found.append(issue("version_mismatch", "critical", "The resume, matching or eligibility answers changed after this recommendation."))
    if mandatory["requirements_changed"]:
        found.append(issue("version_mismatch", "warning", "Newer approved requirements exist; this application stays pinned to its original configuration."))
    return found


def snapshot(db, auth, app_id, recommendation_id, *, round=0, allow_rerun=False):
    app = documents.owned(db, app_id, auth.user.id, staff=True)
    row = review_store.recommendation(db, recommendation_id)
    if row is None or row.application_id != app.id: raise jobs.JobError(404, "Recommendation not found")
    if row.category == "processing_issue": raise jobs.JobError(409, "Resolve the processing issue and rerun screening first")
    source = job_store.get(db, row.job_id)
    if source is None or source.status != "succeeded": raise jobs.JobError(409, "Recommendation is not complete")
    frozen = RecommendationSnapshot.model_validate(source.payload)
    settings = ai_models.applied(db, get_settings())
    return row, QualitySnapshot(**{**frozen.model_dump(mode="json"), "quality_feedback": [],
        "recommendation_id": row.id, "recommendation": row.data, "checks": checks(db, auth.user.id, app.vacancy_id, row, frozen),
        "round": round, "allow_rerun": allow_rerun, "today": datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date().isoformat(),
        "model": settings.llm_model, "base_url": settings.llm_base_url, "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens, "timeout_seconds": settings.scorecard_timeout_seconds,
        })


def enqueue(db, auth, app_id, request, key, *, commit=True, round=0, allow_rerun=False):
    app = documents.owned(db, app_id, auth.user.id, staff=True)
    vacancy = vacancies.scoped(db, app.vacancy_id, auth.user.id, lock=True)
    document_store.application(db, app_id, lock=True)
    fingerprint = jobs.digest(json.dumps({"task": "resume.validate", "application_id": app_id, "round": round, **request.model_dump()}, sort_keys=True))
    existing = job_store.by_key(db, auth.user.id, app.vacancy_id, jobs.digest(key))
    if existing is not None:
        if existing.task_type != "resume.validate" or existing.payload_hash != fingerprint or existing.deleted_at is not None:
            raise jobs.JobError(409, "Idempotency key reserved for another request")
        return jobs.status(db, auth, existing.id)
    if vacancy.status == "archived": raise jobs.JobError(409, "Archived vacancy is read-only")
    row, data = snapshot(db, auth, app_id, request.recommendation_id, round=round, allow_rerun=allow_rerun)
    if commit: recruitment_pipeline.guard_manual(db, data.configuration_id, data.document_id)
    if not any(c.severity == "critical" for c in data.checks) and not configured(get_settings()):
        raise jobs.JobError(503, "Configure the server-side model and credentials")
    for active in store.recent_jobs(db, app_id):
        if active.status in {"queued", "running"} and active.payload == data.model_dump(mode="json"): return jobs.status(db, auth, active.id)
    record, created = job_store.insert_once(db, {"requested_by_id": auth.user.id, "vacancy_id": app.vacancy_id, "application_id": app_id,
        "task_type": "resume.validate", "payload": data.model_dump(mode="json"), "payload_hash": fingerprint, "idempotency_hash": jobs.digest(key),
        "max_attempts": get_settings().job_max_attempts, "status": "queued", "attempts": 0, "available_at": job_store.clock(db)})
    if not created: raise jobs.JobError(409, "Request changed concurrently")
    audit.job_event(db, record, "job.enqueued")
    if commit: recruitment_pipeline.on_manual(db, record); db.commit()
    else: db.flush()
    return jobs.status(db, auth, record.id)


def finish(db, job, data):
    frozen = QualitySnapshot.model_validate(job.payload); result = QualityResult.model_validate(data)
    if job.application_id != frozen.application_id: raise ValueError("Validation scope mismatch")
    if any(c.severity == "critical" for c in frozen.checks):
        if result.output.issues or result.model_calls != 0: raise ValueError("Drifted inputs must not be model-reviewed")
    else: validate_quality(result.output, frozen)
    issues = [c.model_dump(mode="json") for c in frozen.checks] + [i.model_dump(mode="json") for i in result.output.issues]
    row = store.by_job(db, job.id)
    if row is None:
        store.add(db, job_id=job.id, application_id=job.application_id, recommendation_id=frozen.recommendation_id, round=frozen.round,
            verdict=verdict(issues), rerun_target=rerun_target(issues, frozen), data={"issues": issues, "model_calls": result.model_calls})
        audit.record(db, "review.validated", actor_id=job.requested_by_id, vacancy_id=job.vacancy_id, application_id=job.application_id,
            configuration_id=frozen.configuration_id, job_id=job.id, worker_id=job.worker_id, attempt=job.attempts)
    elif row.data["issues"] != issues: raise ValueError("Conflicting validation")
    return result.model_dump(mode="json")


REUSE_IGNORED = frozenset({"recommendation_id", "screening_result_id", "level_source", "today"})


def reuse_validation(db, auth, app_id, earlier, row, key):
    """The quality check of an earlier recommendation, saved again for the same recommendation reused at its level,
    with no model call. Only a check that asked for no rerun, and only when a snapshot built now matches the one it
    reviewed apart from record ids, the date and the model that wrote it. Returns the job, or None and then the pipeline checks again."""
    checked = latest(db, earlier.id)
    if checked is None or checked.rerun_target: return None
    earlier_job = job_store.get(db, checked.job_id); stored = job_store.result(db, checked.job_id)
    if earlier_job is None or earlier_job.status != "succeeded" or stored is None: return None
    try:
        before = QualitySnapshot.model_validate(earlier_job.payload)
        result = QualityResult.model_validate(stored.data)
        _, current = snapshot(db, auth, app_id, row.id, round=before.round, allow_rerun=before.allow_rerun)
    except (jobs.JobError, ValidationError, ValueError): return None
    if not review.matching.same_inputs(before.model_dump(mode="json"), current.model_dump(mode="json"), REUSE_IGNORED | review.matching.PROVIDER_SETTINGS): return None
    source = job_store.get(db, row.job_id)
    # The copy names the model that wrote the check, not the one configured now.
    payload = {**current.model_dump(mode="json"), **{k: v for k, v in before.model_dump(mode="json").items() if k in review.matching.PROVIDER_SETTINGS}}
    job = review.matching.completed_job(db, auth, source, "resume.validate", payload,
        {"task": "resume.validate", "application_id": app_id, "recommendation_id": row.id, "reused_validation": checked.id}, f"{key}:validation")
    job_store.add_result(db, job.id, result.model_dump(mode="json"))
    store.add(db, job_id=job.id, application_id=app_id, recommendation_id=row.id, round=checked.round,
        verdict=checked.verdict, rerun_target=checked.rerun_target, data=checked.data)
    audit.record(db, "review.validation_reused", actor_id=auth.user.id, vacancy_id=job.vacancy_id, application_id=app_id,
        configuration_id=current.configuration_id, job_id=job.id)
    return job


def latest(db, recommendation_id):
    rows = store.for_recommendation(db, recommendation_id)
    return rows[0] if rows else None


def describe(row):
    if row is None: return None
    return {"id": row.id, "job_id": row.job_id, "recommendation_id": row.recommendation_id, "round": row.round,
            "verdict": row.verdict, "rerun_target": row.rerun_target, "issues": row.data["issues"],
            "created_at": display_datetime(row.created_at)}
