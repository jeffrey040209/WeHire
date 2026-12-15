"""Scorecard job/provenance queries and append-only application receipts; no commits."""
from sqlalchemy import select
from app.models import ProcessingJob, ScorecardApplication

TASKS = ("scorecard.generate", "scorecard.revise")


def recent(db, vacancy_id, configuration_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.task_type.in_(TASKS),
        ProcessingJob.payload["configuration_id"].as_integer() == configuration_id)
        .order_by(ProcessingJob.id.desc()).limit(20)))


def receipt(db, job_id):
    return db.scalar(select(ScorecardApplication).where(ScorecardApplication.job_id == job_id))


def latest_receipt(db, config_id):
    return db.scalar(select(ScorecardApplication).where(ScorecardApplication.configuration_id == config_id)
        .order_by(ScorecardApplication.applied_revision.desc()).limit(1))


def applied_to(db, config_id, revision):
    return db.scalar(select(ScorecardApplication).where(ScorecardApplication.configuration_id == config_id,
        ScorecardApplication.applied_revision == revision))


def save_receipt(db, job_id, config_id, revision, actor_id):
    record = ScorecardApplication(job_id=job_id, configuration_id=config_id, applied_revision=revision, applied_by=actor_id)
    db.add(record)
    db.flush()
    return record


def active(db, vacancy_id, configuration_id):
    return db.scalar(select(ProcessingJob).where(
        ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.task_type.in_(TASKS),
        ProcessingJob.payload["configuration_id"].as_integer() == configuration_id,
        ProcessingJob.status.in_(["queued", "running"]),
        ProcessingJob.deleted_at.is_(None)).order_by(ProcessingJob.id.desc()).limit(1))
