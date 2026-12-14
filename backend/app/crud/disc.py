"""Persistence only; caller holds vacancy/application locks and checks permissions."""
from sqlalchemy import select
from app.models.disc import BuiltinDiscSubmission, BuiltinDiscDraft, BuiltinDiscReport


def submission(db, application_id, *, include_deleted=False):
    return db.scalar(select(BuiltinDiscSubmission).where(BuiltinDiscSubmission.application_id == application_id)
        .execution_options(include_deleted=include_deleted))


def add(db, **values):
    record = BuiltinDiscSubmission(**values)
    db.add(record)
    db.flush()
    return record


def draft(db, application_id, *, include_deleted=False):
    return db.scalar(select(BuiltinDiscDraft).where(BuiltinDiscDraft.application_id == application_id)
        .execution_options(include_deleted=include_deleted))


def add_draft(db, **values):
    row = BuiltinDiscDraft(**values)
    db.add(row)
    db.flush()
    return row


def report(db, submission_id):
    return db.scalar(select(BuiltinDiscReport).where(BuiltinDiscReport.submission_id == submission_id))


def add_report(db, **values):
    row = BuiltinDiscReport(**values)
    db.add(row)
    db.flush()
    return row


def set_job(row, job_id):
    row.job_id = job_id


def save_commentary(row, data):
    row.commentary = data
