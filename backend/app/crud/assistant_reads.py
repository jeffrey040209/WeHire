"""Bounded read queries shared by assistant tools; no commits."""

from sqlalchemy import select, func
from app.models import ProcessingJob, Application
from app.crud.application_overview import statement


def applications(db, vacancy_id, recommendation, decision, limit, offset):
    query = statement(recommendation, decision).where(
        Application.vacancy_id == vacancy_id
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    return (
        list(
            db.scalars(
                query.order_by(Application.id.desc()).limit(limit).offset(offset)
            )
        ),
        total,
    )


def jobs(db, vacancy_id):
    return list(
        db.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.vacancy_id == vacancy_id,
                ProcessingJob.task_type != "assistant.chat",
            )
            .order_by(ProcessingJob.id.desc())
            .limit(20)
        )
    )
