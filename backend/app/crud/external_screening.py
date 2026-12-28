"""External intake persistence; services own permissions, locks and transactions."""
from sqlalchemy import select
from app.models import Application, Document, ExternalResumeReceipt, ProcessingJob, ScreeningDecision
from app.crud import pipeline


def receipt_by_key(db, vacancy_id, key):
    return db.scalar(select(ExternalResumeReceipt).where(ExternalResumeReceipt.vacancy_id == vacancy_id,
        ExternalResumeReceipt.request_key == key)
        .execution_options(include_deleted=True))


def active_receipt_by_content(db, vacancy_id, digest):
    return db.scalar(
        select(ExternalResumeReceipt)
        .join(Application, Application.id == ExternalResumeReceipt.application_id)
        .where(
            ExternalResumeReceipt.vacancy_id == vacancy_id,
            ExternalResumeReceipt.content_hash == digest,
            ExternalResumeReceipt.deleted_at.is_(None),
            Application.deleted_at.is_(None),
        )
        .order_by(ExternalResumeReceipt.id.desc())
        .limit(1)
    )


def add_application(db, vacancy_id, name):
    row = Application(vacancy_id=vacancy_id, candidate_user_id=None, external_name=name)
    db.add(row); db.flush()
    return row


def add_receipt(db, **values):
    row = ExternalResumeReceipt(**values)
    db.add(row); db.flush()
    return row


def file_names(db, vacancy_id):
    """The file names of the vacancy's uploaded resumes that are still in the list."""
    return list(db.scalars(select(Document.original_filename).join(Application, Application.id == Document.application_id)
        .where(Application.vacancy_id == vacancy_id, Application.candidate_user_id.is_(None), Application.external_name.is_not(None))))


def page(db, vacancy_id, limit, offset):
    return list(db.scalars(select(Application).where(Application.vacancy_id == vacancy_id,
        Application.candidate_user_id.is_(None), Application.external_name.is_not(None))
        .order_by(Application.id.desc()).limit(limit).offset(offset)))


def latest_document(db, application_id):
    return db.scalar(select(Document).where(Document.application_id == application_id)
        .order_by(Document.version.desc()).limit(1))


def run(db, document_id):
    return pipeline.by_scope(db, f"screening:{document_id}")


def has_any_job(db, application_id):
    return db.scalar(select(ProcessingJob.id).where(ProcessingJob.application_id == application_id).limit(1)) is not None


def job(db, job_id):
    return db.get(ProcessingJob, job_id) if job_id else None


def has_active_job(db, application_id):
    return db.scalar(select(ProcessingJob.id).where(ProcessingJob.application_id == application_id,
        ProcessingJob.status.in_(("queued", "running"))).limit(1)) is not None


def has_decision(db, application_id):
    return db.scalar(select(ScreeningDecision.id).where(ScreeningDecision.application_id == application_id).limit(1)) is not None


def receipts(db, application_id):
    return list(db.scalars(select(ExternalResumeReceipt).where(ExternalResumeReceipt.application_id == application_id)))


def stage_jobs(db, application_id, task_types, since):
    """Screening jobs for one application created since its run began, oldest first."""
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.application_id == application_id,
        ProcessingJob.task_type.in_(task_types), ProcessingJob.created_at >= since)
        .order_by(ProcessingJob.id)))
