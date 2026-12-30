from app.services import ai_models
from app.services import recruitment_pipeline
"""Scoped generation snapshots, explicit review/application and fenced proposal completion."""
import json
from app.agents import scorecard_drafting
from app.agents.scorecard_drafting import configured
from app.core.config import get_settings
from app.crud import jobs as job_store, vacancies as vacancy_store, scorecards as store
from app.schemas.scorecard import GenerationResult, GenerationSnapshot
from app.services import audit, jobs, vacancies, vacancy_context
from app.services.document_processing import ProcessingError
from app.workers import handlers


def source(db, auth, vacancy_id, config_id, *, lock=False):
    vacancy = vacancies.scoped(db, vacancy_id, auth.user.id, lock=lock)
    return vacancy, vacancies.get_version(db, vacancy, config_id)


def current(db, job):
    payload = GenerationSnapshot.model_validate(job.payload)
    config = vacancy_store.configuration(db, job.vacancy_id, payload.configuration_id)
    if config is None or config.status != "draft" or config.revision < payload.source_revision:
        return False
    # General draft revisions also include salary-only and unchanged saves. Compare
    # the actual model inputs, while fencing out a subsequently applied scorecard.
    applied = store.latest_receipt(db, config.id)
    if applied and applied.applied_revision > payload.source_revision:
        return False
    return vacancies.same_context(config, payload.brief.model_dump(include=set(vacancies.CONTEXT_FIELDS)))


def view(db, auth, job):
    data = jobs.status(db, auth, job.id)
    applied = store.receipt(db, job.id)
    data.update(configuration_id=job.payload["configuration_id"], source_revision=job.payload["source_revision"],
        stale=not current(db, job), applied_revision=applied.applied_revision if applied else None)
    return data


def enqueue(db, auth, vacancy_id, config_id, request, key,*,commit=True):
    vacancy, config = source(db, auth, vacancy_id, config_id, lock=True)
    vacancies.editable(vacancy)
    # Fingerprint the public request, not changing provider settings/source snapshots:
    # a retry of an accepted enqueue returns the original job even after the draft changes.
    fingerprint = jobs.digest(json.dumps({"configuration_id": config_id, **request.model_dump()}, sort_keys=True))
    existing = job_store.by_key(db, auth.user.id, vacancy_id, jobs.digest(key))
    if existing is not None:
        if existing.deleted_at is not None or existing.payload_hash != fingerprint or existing.task_type not in store.TASKS:
            raise jobs.JobError(409, "Idempotency key is reserved for a different request")
        audit.job_event(db, existing, "job.enqueue_replayed")
        (db.commit() if commit else db.flush())
        return view(db, auth, existing)
    if commit:recruitment_pipeline.guard_manual(db,config_id,stage="scorecard")
    vacancies.ensure_draft(config, request.revision)
    if store.active(db, vacancy_id, config_id):
        raise jobs.JobError(409, "Scorecard generation is already processing for this configuration")
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        raise jobs.JobError(503, "Configure Alibaba Model Studio credentials, endpoint and model on the server")
    if not config.seniority or not (config.jd.strip() or config.responsibilities.strip()):
        raise jobs.JobError(422, "Save seniority and a role description or responsibilities before generation")
    previous = None
    if request.parent_job_id:
        parent = job_store.get(db, request.parent_job_id)
        if parent is None or parent.vacancy_id != vacancy_id or parent.task_type not in store.TASKS or parent.payload["configuration_id"] != config_id:
            raise jobs.JobError(404, "Proposal not found")
        result = job_store.result(db, parent.id)
        applied = store.receipt(db, parent.id)
        usable = current(db, parent) or (applied and applied.applied_revision == config.revision)
        if parent.status != "succeeded" or result is None or not usable:
            raise jobs.JobError(409, "Parent proposal is unavailable or stale; generate a fresh proposal")
        previous = GenerationResult.model_validate(result.data).proposal
    payload = GenerationSnapshot(configuration_id=config.id, source_revision=config.revision, is_external=vacancy.is_external,
        brief={key: getattr(config, key) for key in vacancies.CONTEXT_FIELDS},
        model=settings.llm_model, base_url=settings.llm_base_url,
         timeout_seconds=settings.scorecard_timeout_seconds,
        temperature=settings.llm_temperature,max_tokens=settings.llm_max_tokens,
        parent_job_id=request.parent_job_id, instruction=request.instruction, previous_proposal=previous,
        context=vacancy_context.snapshot(db, vacancy, config, auth.user.id))
    job, created = job_store.insert_once(db, {"requested_by_id": auth.user.id, "vacancy_id": vacancy_id,
        "application_id": None, "task_type": "scorecard.revise" if previous else "scorecard.generate",
        "payload": payload.model_dump(mode="json"), "payload_hash": fingerprint, "idempotency_hash": jobs.digest(key),
        "max_attempts": settings.job_max_attempts, "status": "queued", "attempts": 0, "available_at": job_store.clock(db)})
    if not created or job.payload_hash != fingerprint:
        raise jobs.JobError(409, "Generation changed concurrently; retry with the original request")
    audit.job_event(db, job, "job.enqueued")
    (recruitment_pipeline.on_manual(db,job) if commit else None)
    (db.commit() if commit else db.flush())
    return view(db, auth, job)


def process(context, snapshot):
    """Search the frozen Knowledge Base files for project background, then draft the scorecard."""
    passages = []
    recorder = getattr(context, "llm_recorder", None)
    if snapshot.context and snapshot.context.sources and recorder is not None:
        with context.data_sessions() as db:
            job = job_store.get(db, recorder.lease.job_id)
            config = vacancy_store.configuration(db, job.vacancy_id, snapshot.configuration_id)
            try:
                # Retrieval closes transactions around model calls; records remain references only.
                passages = vacancy_context.retrieve(db, snapshot.context, config, job.requested_by_id, context=context)["items"]
            except vacancy_context.ContextError as error:
                if error.status >= 500:
                    raise handlers.TransientTaskError() from None
                raise ProcessingError("draft_inputs_changed") from None
        context.check()
    return scorecard_drafting.draft(context, snapshot, passages=passages)


def finish(db, job, validated):
    snapshot = GenerationSnapshot.model_validate(job.payload)
    result = GenerationResult.model_validate(validated)
    for key in ("configuration_id", "source_revision", "provider", "model"):
        if getattr(result, key) != getattr(snapshot, key):
            raise ValueError("Result provenance does not match source")
    if snapshot.is_external and result.proposal.mandatory_rules:
        raise ValueError("External scorecards cannot contain mandatory rules")
    result.stale_at_completion = not current(db, job)
    audit.record(db, "scorecard.proposal_saved", actor_id=job.requested_by_id, vacancy_id=job.vacancy_id,
        configuration_id=snapshot.configuration_id, job_id=job.id, worker_id=job.worker_id, attempt=job.attempts)
    return result.model_dump(mode="json")


def apply(db, auth, vacancy_id, config_id, job_id, request):
    vacancy, config = source(db, auth, vacancy_id, config_id, lock=True)
    vacancies.editable(vacancy)
    job = job_store.get(db, job_id)
    if job is None or job.vacancy_id != vacancy_id or job.task_type not in store.TASKS or job.payload["configuration_id"] != config_id:
        raise jobs.JobError(404, "Proposal not found")
    vacancies.ensure_draft(config, request.revision)
    receipt = store.receipt(db, job_id)
    if receipt:
        if config.revision != receipt.applied_revision:
            raise jobs.JobError(409, "This proposal was already applied to an earlier revision")
        return vacancies.vacancy_view(db, vacancy)
    result = job_store.result(db, job_id)
    if job.status != "succeeded" or result is None or not current(db, job):
        raise jobs.JobError(409, "Proposal is unavailable or stale; generate again")
    proposal = GenerationResult.model_validate(result.data).proposal
    if vacancy.is_external and proposal.mandatory_rules:
        raise jobs.JobError(422, "External scorecards cannot contain mandatory rules")
    vacancy_store.replace_contents(db, config, {}, [r.model_dump() for r in proposal.mandatory_rules],
        [c.model_dump() for c in proposal.criteria])
    store.save_receipt(db, job_id, config.id, config.revision, auth.user.id)
    audit.record(db, "scorecard.applied", actor_id=auth.user.id, vacancy_id=vacancy_id, configuration_id=config.id, job_id=job.id)
    recruitment_pipeline.on_reviewed_stage(db, job, 'scorecard', auth.user.id)
    db.commit()
    return vacancies.vacancy_view(db, vacancy)


def list_jobs(db, auth, vacancy_id, config_id):
    source(db, auth, vacancy_id, config_id)
    return {"items": [view(db, auth, job) for job in store.recent(db, vacancy_id, config_id)]}
