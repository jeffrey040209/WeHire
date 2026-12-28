"""Scoped external resume intake; file receipt and explicit screening are separate actions."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from app.crud.application_overview import score_for_application
from app.core.datetime_display import display_datetime
from app.core.file_names import numbered
from app.db.soft_delete import soft_delete
from app.crud import external_screening as store, documents as files, vacancies as configurations
from app.services import vacancies, documents, application_context, audit, recruitment_pipeline, jobs, matching


def scoped(db, vacancy_id, actor_id, *, lock=False):
    vacancy = vacancies.scoped(db, vacancy_id, actor_id, lock=lock)
    if not vacancy.is_external:
        raise jobs.JobError(409, "External uploads require an external vacancy")
    if vacancy.status != "approved":
        raise jobs.JobError(409, "Approve this external vacancy and scorecard before uploading resumes")
    return vacancy


def versions(db, vacancy_id):
    """The approved scorecard version new resumes are screened against, and any newer draft."""
    rows = configurations.configurations(db, vacancy_id)
    return (next((v for v in rows if v.status == "approved"), None), next((v for v in rows if v.status == "draft"), None))


def open_for_new_resumes(db, vacancy_id):
    """While a newer version is a draft, new resumes would be screened against the old approved scorecard
    without staff noticing. Pause new uploads and screening until the draft is approved or discarded;
    results already screened, retries and removals are unaffected."""
    _, draft = versions(db, vacancy_id)
    if draft is not None:
        raise jobs.JobError(409, f"Version {draft.version} is still a draft. Approve or discard it before "
            "uploading or screening new resumes.")


def upload(db, vacancy_id, auth, key, name, data, kind, text):
    vacancy = scoped(db, vacancy_id, auth.user.id, lock=True)
    digest = sha256(data).hexdigest()
    request_key = sha256(key.encode()).hexdigest()
    receipt = store.receipt_by_key(db, vacancy.id, request_key)
    if receipt is None:
        # The vacancy lock serializes duplicate checks and inserts for active uploads.
        receipt = store.active_receipt_by_content(db, vacancy.id, digest)
    if receipt:
        app = files.application(db, receipt.application_id)
        doc = store.latest_document(db, receipt.application_id)
        if receipt.deleted_at is not None or app is None or doc is None or receipt.content_hash != digest:
            raise jobs.JobError(409, "Upload key or file belongs to an archived or different submission")
        db.commit()
        return {"application_id": app.id, "document": documents.view(doc), "replayed": True}
    if vacancy.intake_closed_at is not None:
        raise jobs.JobError(409, "Intake is closed. Reopen intake before uploading new resumes.")
    open_for_new_resumes(db, vacancy.id)
    config = files.approved_configuration(db, vacancy.id)
    if config is None:
        raise jobs.JobError(409, "Approved scorecard unavailable")
    app = store.add_application(db, vacancy.id, Path(name).stem[:255])
    application_context.pin(db, app, config, auth.user.id, "staff_external")
    # A different resume under a name already in the list is kept, numbered so the two can be told apart
    # (an identical file was matched above and is not added again).
    saved_as = numbered(name, store.file_names(db, vacancy.id))
    doc = files.add(db, app.id, config.id, auth.user.id, saved_as, kind, documents.MEDIA[kind], data, text)
    store.add_receipt(db, vacancy_id=vacancy.id, application_id=app.id, uploaded_by=auth.user.id,
        request_key=request_key, content_hash=digest)
    audit.record(db, "external.resume_uploaded", actor_id=auth.user.id, vacancy_id=vacancy.id,
        application_id=app.id, configuration_id=config.id)
    db.commit()
    return {"application_id": app.id, "document": documents.view(doc), "replayed": False}


STAGES = ("resume.extract", "resume.match", "resume.recommend", "resume.validate")


def _iso(value):
    return value.isoformat() if value else None


def timeline(db, application_id, run):
    """Current round of each screening stage, in pipeline order. A retry replaces its failed job, and a
    quality rerun of an earlier stage clears the later stages so they show as pending again."""
    current = {}
    for job in store.stage_jobs(db, application_id, STAGES, run.created_at):
        index = STAGES.index(job.task_type)
        current = {key: value for key, value in current.items() if STAGES.index(key) < index}
        current[job.task_type] = job
    return [jobs.progress_step(db, job) for job in current.values()]


def comparison(db, application_id, document):
    """A side-by-side score against another level that is still queued or running, so the row can show it working."""
    if document is None:
        return None
    for job in matching.store.comparison_jobs(db, application_id, document.id):
        if job.status in {"queued", "running"}:
            return {"job_id": job.id, "level": job.payload.get("level"), "status": job.status, **matching.comparison_progress(db, job)}
    return None


def field_years(db, application_id, doc):
    """Years in the role's field from this resume's latest screening, shown beside the specialist years that
    placed the level; None for older screenings (one judgment only) or before any screening."""
    if doc is None:
        return None
    latest = matching.store.recent_jobs(db, application_id, doc.id)
    payload = latest[0].payload if latest else {}
    return payload.get("field_years") if payload.get("relevant_years") is not None else None


def listing(db, vacancy_id, auth, limit=20, offset=0):
    vacancy = scoped(db, vacancy_id, auth.user.id)
    approved, draft = versions(db, vacancy_id)
    every = configurations.configurations(db, vacancy_id)
    version_of = {v.id: v.version for v in every}
    # Staff see scorecards numbered by approval (1, 2, 3…): drafts that were never approved don't count.
    number_of = {v.id: n for n, v in enumerate(sorted((v for v in every if v.approved_at is not None), key=lambda v: v.version), 1)}
    items = []
    for app in store.page(db, vacancy_id, limit, offset):
        doc = store.latest_document(db, app.id)
        run = store.run(db, doc.id) if doc else None
        progress = recruitment_pipeline.summary(db, run) if run else None
        calculation = screened_at = None
        if progress and progress["status"] in {"ready", "finished"}:
            # Screened at: when the run's last stage finished.
            stage = store.job(db, run.stage_job_id)
            screened_at = display_datetime(stage.completed_at) if stage and stage.completed_at else None
            if not progress["superseded"]:
                calculation = score_for_application(db, app.id)
        if progress and progress["status"] not in {"ready", "finished"}:
            progress = {**progress, "started_at": _iso(run.created_at), "steps": timeline(db, app.id, run)}
        items.append({"application_id": app.id, "name": app.external_name, "email": app.external_email, "phone": app.external_phone,
            "level": app.level, "level_source": app.level_source, "experience_years": app.experience_years,
            "field_years": field_years(db, app.id, doc),
            "document": documents.view(doc) if doc else None, "screened_at": screened_at,
            "version": version_of.get(doc.configuration_id) if doc else None,
            "scorecard": number_of.get(doc.configuration_id) if doc else None,
            "progress": progress, "comparison": comparison(db, app.id, doc), "screening_score": calculation.get("final_total") if calculation else None,
            "decided": store.has_decision(db, app.id)})
    return {"items": items, "limit": limit, "offset": offset, "server_time": _iso(datetime.now(timezone.utc)),
        "intake_closed": vacancy.intake_closed_at is not None,
        "screening_version": approved.version if approved else None, "draft_version": draft.version if draft else None,
        "screening_scorecard": number_of.get(approved.id) if approved else None,
        # Approving the draft makes the next scorecard number.
        "next_scorecard": len(number_of) + 1 if draft else None}


def start(db, vacancy_id, auth, payload):
    scoped(db, vacancy_id, auth.user.id, lock=True)
    open_for_new_resumes(db, vacancy_id)
    if not recruitment_pipeline.enabled():
        raise jobs.JobError(409, "Enable recruitment automation before starting external screening")
    # Validate every selected record before queuing anything.
    sources = []
    for identifier in dict.fromkeys(payload.application_ids):
        app = documents.owned(db, identifier, auth.user.id, staff=True)
        if app.vacancy_id != vacancy_id or app.candidate_user_id is not None or not app.external_name:
            raise jobs.JobError(404, "External submission not found")
        doc = store.latest_document(db, app.id)
        if doc is None: raise jobs.JobError(409, "Resume unavailable")
        sources.append((app, doc))
    for app, doc in sources:
        run = store.run(db, doc.id)
        if run is None:
            run = recruitment_pipeline.new(db, "screening", vacancy_id, doc.configuration_id, auth.user.id, document=doc)
            # Errors roll the whole enqueue transaction back; no successful acknowledgement for failed dispatch.
            recruitment_pipeline.advance(db, run)
        # Existing runs are never restarted by double clicks or another request key.
    db.commit()
    return {"accepted": len(sources)}


def remove(db, vacancy_id, auth, application_id):
    """Archive one uploaded external resume, screened or not. Rows are retained (soft delete; the file,
    scorecard pin, screening results and audit trail are append-only) and hidden from every list.
    Not while screening is still running, and never once staff have saved a decision."""
    vacancy = scoped(db, vacancy_id, auth.user.id, lock=True)
    app = documents.owned(db, application_id, auth.user.id, staff=True)
    if app.vacancy_id != vacancy.id or app.candidate_user_id is not None or not app.external_name:
        raise jobs.JobError(404, "External submission not found")
    doc = store.latest_document(db, app.id)
    run = store.run(db, doc.id) if doc else None
    if store.has_decision(db, app.id):
        raise jobs.JobError(409, "A decision has been saved for this candidate, so the resume can no longer be removed.")
    # A run is left "processing" on a failed or finished stage so staff can resume it; read its status as the screen
    # shows it, so a resume whose screening stopped can be removed.
    if (run is not None and recruitment_pipeline.summary(db, run)["status"] in {"pending", "processing"}) or store.has_active_job(db, app.id):
        raise jobs.JobError(409, "Screening is still running. Remove the resume once it finishes.")
    for receipt in store.receipts(db, app.id):
        soft_delete(db, receipt)
    soft_delete(db, app)
    audit.record(db, "external.resume_removed", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=app.id)
    db.commit()
    return {"application_id": app.id, "removed": True}
