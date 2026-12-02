from sqlalchemy import select

from app.models import (
    ScreeningRecommendation,
    ScreeningDecision,
    ScreeningResult,
    ProcessingJob,
)


def screening(db, identifier):
    return db.get(ScreeningResult, identifier)


def recommendations(db, app_id):
    return list(
        db.scalars(
            select(ScreeningRecommendation)
            .where(ScreeningRecommendation.application_id == app_id)
            .order_by(ScreeningRecommendation.id.desc())
            .limit(100)
        )
    )


def recommendation(db, identifier):
    return db.get(ScreeningRecommendation, identifier)


def by_job(db, job_id):
    return db.scalar(
        select(ScreeningRecommendation)
        .where(ScreeningRecommendation.job_id == job_id)
    )


def decisions(db, app_id):
    return list(
        db.scalars(
            select(ScreeningDecision)
            .where(ScreeningDecision.application_id == app_id)
            .order_by(ScreeningDecision.id.desc())
            .limit(100)
        )
    )


def receipt(db, app_id, key):
    return db.scalar(
        select(ScreeningDecision)
        .where(
            ScreeningDecision.application_id == app_id,
            ScreeningDecision.idempotency_key == key,
        )
        .execution_options(include_deleted=True)
    )


def add_recommendation(db, **values):
    row = ScreeningRecommendation(**values)
    db.add(row)
    db.flush()
    return row


def add_decision(db, **values):
    row = ScreeningDecision(**values)
    db.add(row)
    db.flush()
    return row


def recent_jobs(db, app_id):
    return list(
        db.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.application_id == app_id,
                ProcessingJob.task_type == "resume.recommend",
            )
            .order_by(ProcessingJob.id.desc())
            .limit(100)
        )
    )
