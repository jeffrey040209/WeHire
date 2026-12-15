"""Persistence only; caller holds vacancy/application locks and checks permissions."""
from sqlalchemy import select
from app.models import Application
from app.models.iq import BuiltinIqSubmission, BuiltinIqDraft


def submission(db, application_id, *, include_deleted=False):
    return db.scalar(select(BuiltinIqSubmission).where(BuiltinIqSubmission.application_id == application_id)
        .execution_options(include_deleted=include_deleted))



def reusable(db, application, since):
    """The candidate's latest result from another role's live application, submitted on or after since."""
    return db.scalar(select(BuiltinIqSubmission).join(Application, Application.id == BuiltinIqSubmission.application_id)
        .where(Application.candidate_user_id == application.candidate_user_id, Application.id != application.id,
            Application.vacancy_id != application.vacancy_id, Application.deleted_at.is_(None),
            BuiltinIqSubmission.created_at >= since)
        .order_by(BuiltinIqSubmission.created_at.desc(), BuiltinIqSubmission.id.desc()).limit(1))

def add(db, **values):
    record = BuiltinIqSubmission(**values)
    db.add(record)
    db.flush()
    return record


def draft(db, application_id, *, include_deleted=False):
    return db.scalar(select(BuiltinIqDraft).where(BuiltinIqDraft.application_id == application_id)
        .execution_options(include_deleted=include_deleted))


def add_draft(db, **values):
    row = BuiltinIqDraft(**values)
    db.add(row)
    db.flush()
    return row
