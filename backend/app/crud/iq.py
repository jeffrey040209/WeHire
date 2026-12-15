"""Persistence only; caller holds vacancy/application locks and checks permissions."""
from sqlalchemy import select
from app.models.iq import BuiltinIqSubmission, BuiltinIqDraft


def submission(db, application_id, *, include_deleted=False):
    return db.scalar(select(BuiltinIqSubmission).where(BuiltinIqSubmission.application_id == application_id)
        .execution_options(include_deleted=include_deleted))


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
