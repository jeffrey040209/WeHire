"""Append-only screening quality validations and their jobs."""
from sqlalchemy import select
from app.models import ScreeningValidation, ProcessingJob


def by_job(db, job_id):
    return db.scalar(select(ScreeningValidation).where(ScreeningValidation.job_id == job_id))


def for_recommendation(db, recommendation_id):
    return list(db.scalars(select(ScreeningValidation).where(ScreeningValidation.recommendation_id == recommendation_id)
                           .order_by(ScreeningValidation.id.desc()).limit(20)))


def add(db, **values):
    row = ScreeningValidation(**values)
    db.add(row)
    db.flush()
    return row


def recent_jobs(db, app_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.application_id == app_id,
        ProcessingJob.task_type == "resume.validate").order_by(ProcessingJob.id.desc()).limit(100)))
