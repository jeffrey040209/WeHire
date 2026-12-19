"""Scoped external resume intake; file receipt and explicit screening are separate actions."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from app.crud.application_overview import score_for_application
from app.db.soft_delete import soft_delete
from app.crud import external_screening as store, documents as files
from app.services import vacancies, documents, application_context, audit, recruitment_pipeline, jobs


def scoped(db, vacancy_id, actor_id, *, lock=False):
    vacancy = vacancies.scoped(db, vacancy_id, actor_id, lock=lock)
    if not vacancy.is_external:
        raise jobs.JobError(409, "External uploads require an external vacancy")
    if vacancy.status != "approved":
        raise jobs.JobError(409, "Approve this external vacancy and scorecard before uploading resumes")
    return vacancy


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
    config = files.approved_configuration(db, vacancy.id)
    if config is None:
        raise jobs.JobError(409, "Approved scorecard unavailable")
    app = store.add_application(db, vacancy.id, Path(name).stem[:255])
    application_context.pin(db, app, config, auth.user.id, "staff_external")
    doc = files.add(db, app.id, config.id, auth.user.id, name, kind, documents.MEDIA[kind], data, text)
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
    return [{"stage": job.task_type, "status": job.status, "queued_at": _iso(job.created_at),
        "started_at": _iso(job.started_at), "completed_at": _iso(job.completed_at)} for job in current.values()]


def listing(db, vacancy_id, auth, limit=20, offset=0):
    scoped(db, vacancy_id, auth.user.id)
    items = []
    for app in store.page(db, vacancy_id, limit, offset):
        doc = store.latest_document(db, app.id)
        run = store.run(db, doc.id) if doc else None
        progress = recruitment_pipeline.summary(db, run) if run else None
        calculation = None
        if progress and progress["status"] in {"ready", "finished"} and not progress["superseded"]:
            calculation = score_for_application(db, app.id)
        if progress and progress["status"] not in {"ready", "finished"}:
            progress = {**progress, "started_at": _iso(run.created_at), "steps": timeline(db, app.id, run)}
        items.append({"application_id": app.id, "name": app.external_name, "email": app.external_email, "phone": app.external_phone,
            "document": documents.view(doc) if doc else None,
            "progress": progress, "screening_score": calculation.get("final_total") if calculation else None})
    return {"items": items, "limit": limit, "offset": offset, "server_time": _iso(datetime.now(timezone.utc))}


def start(db, vacancy_id, auth, payload):
    scoped(db, vacancy_id, auth.user.id, lock=True)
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
    """Archive one uploaded external resume that was never screened. Rows are retained (soft delete;
    the file, scorecard pin and audit trail are append-only) and hidden from every list. Once
    screening has started, the application and its results stay."""
    vacancy = scoped(db, vacancy_id, auth.user.id, lock=True)
    app = documents.owned(db, application_id, auth.user.id, staff=True)
    if app.vacancy_id != vacancy.id or app.candidate_user_id is not None or not app.external_name:
        raise jobs.JobError(404, "External submission not found")
    doc = store.latest_document(db, app.id)
    run = store.run(db, doc.id) if doc else None
    if run is not None or store.has_any_job(db, app.id):
        raise jobs.JobError(409, "Only resumes that have not been screened can be removed.")
    for receipt in store.receipts(db, app.id):
        soft_delete(db, receipt)
    soft_delete(db, app)
    audit.record(db, "external.resume_removed", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=app.id)
    db.commit()
    return {"application_id": app.id, "removed": True}
