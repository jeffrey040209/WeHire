"""Persistence only; caller holds vacancy/application locks and checks permissions."""
from sqlalchemy import select
from app.models import Application
from app.models.disc import BuiltinDiscSubmission, BuiltinDiscDraft, BuiltinDiscReport, BuiltinDiscRoleFit


def submission(db, application_id, *, include_deleted=False):
    return db.scalar(select(BuiltinDiscSubmission).where(BuiltinDiscSubmission.application_id == application_id)
        .execution_options(include_deleted=include_deleted))



def reusable(db, application, since):
    """The candidate's latest result from another role's live application, submitted on or after since."""
    return db.scalar(select(BuiltinDiscSubmission).join(Application, Application.id == BuiltinDiscSubmission.application_id)
        .where(Application.candidate_user_id == application.candidate_user_id, Application.id != application.id,
            Application.vacancy_id != application.vacancy_id, Application.deleted_at.is_(None),
            BuiltinDiscSubmission.created_at >= since)
        .order_by(BuiltinDiscSubmission.created_at.desc(), BuiltinDiscSubmission.id.desc()).limit(1))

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


def role_fit(db, application_id, submission_id):
    return db.scalar(select(BuiltinDiscRoleFit).where(BuiltinDiscRoleFit.application_id == application_id,
        BuiltinDiscRoleFit.submission_id == submission_id))


def add_role_fit(db, **values):
    row = BuiltinDiscRoleFit(**values)
    db.add(row)
    db.flush()
    return row
