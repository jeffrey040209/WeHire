"""External intake persistence; services own permissions, locks and transactions."""
from sqlalchemy import or_, select
from app.models import Application, Document, ExternalResumeReceipt
from app.crud import pipeline


def receipt(db, vacancy_id, key, digest):
    return db.scalar(select(ExternalResumeReceipt).where(ExternalResumeReceipt.vacancy_id == vacancy_id,
        or_(ExternalResumeReceipt.request_key == key, ExternalResumeReceipt.content_hash == digest))
        .order_by((ExternalResumeReceipt.request_key == key).desc()).limit(1)
        .execution_options(include_deleted=True))


def add_application(db, vacancy_id, name):
    row = Application(vacancy_id=vacancy_id, candidate_user_id=None, external_name=name)
    db.add(row); db.flush()
    return row


def add_receipt(db, **values):
    row = ExternalResumeReceipt(**values)
    db.add(row); db.flush()
    return row


def page(db, vacancy_id, limit, offset):
    return list(db.scalars(select(Application).where(Application.vacancy_id == vacancy_id,
        Application.candidate_user_id.is_(None), Application.external_name.is_not(None))
        .order_by(Application.id.desc()).limit(limit).offset(offset)))


def latest_document(db, application_id):
    return db.scalar(select(Document).where(Document.application_id == application_id)
        .order_by(Document.version.desc()).limit(1))


def run(db, document_id):
    return pipeline.by_scope(db, f"screening:{document_id}")
