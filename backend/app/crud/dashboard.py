"""Assignment-scoped, unpaginated database aggregates; no LLM arithmetic."""

from sqlalchemy import select, func
from app.models import Vacancy, VacancyAssignment, Application, ProcessingJob
from app.models.vacancy import VacancyConfiguration, VacancyLifecycle
from app.crud.application_overview import labels


def assigned_ids(user_id):
    return (
        select(VacancyAssignment.vacancy_id)
        .join(Vacancy, Vacancy.id == VacancyAssignment.vacancy_id)
        .where(VacancyAssignment.user_id == user_id)
    )


def vacancies(db, user_id, identifier=None):
    query = select(Vacancy).where(Vacancy.id.in_(assigned_ids(user_id)))
    if identifier is not None:
        query = query.where(Vacancy.id == identifier)
    return list(db.scalars(query.order_by(Vacancy.id)))


def metrics(db, user_id, start, end, identifier=None):
    ids = (
        assigned_ids(user_id)
        if identifier is None
        else select(Vacancy.id).where(
            Vacancy.id == identifier, Vacancy.id.in_(assigned_ids(user_id))
        )
    )
    apps = select(Application.id).where(
        Application.vacancy_id.in_(ids),
        Application.created_at >= start,
        Application.created_at < end,
    )

    def groups(expression):
        return dict(
            db.execute(
                select(expression, func.count())
                .select_from(Application)
                .where(Application.id.in_(apps))
                .group_by(expression)
            ).all()
        )

    recommendation, decision = labels()
    by_recommendation = groups(recommendation)
    by_decision = groups(decision)
    vacancy_status = func.coalesce(VacancyLifecycle.status, "draft")
    vacancy_counts = dict(
        db.execute(
            select(vacancy_status, func.count())
            .select_from(Vacancy)
            .outerjoin(VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id)
            .where(Vacancy.id.in_(ids))
            .group_by(vacancy_status)
        ).all()
    )
    pending = (
        db.scalar(
            select(func.count())
            .select_from(VacancyConfiguration)
            .where(
                VacancyConfiguration.vacancy_id.in_(ids),
                VacancyConfiguration.status == "draft",
            )
        )
        or 0
    )
    jobs = dict(
        db.execute(
            select(ProcessingJob.status, func.count())
            .where(
                ProcessingJob.vacancy_id.in_(ids),
                ProcessingJob.created_at >= start,
                ProcessingJob.created_at < end,
            )
            .group_by(ProcessingJob.status)
        ).all()
    )
    by_vacancy = list(
        db.execute(
            select(Vacancy.id, Vacancy.title, func.count(Application.id))
            .join(Application, Application.vacancy_id == Vacancy.id)
            .where(Application.id.in_(apps))
            .group_by(Vacancy.id, Vacancy.title)
            .order_by(func.count(Application.id).desc(), Vacancy.id)
            .limit(12)
        ).all()
    )
    local_time = (
        func.timezone("Asia/Kuala_Lumpur", Application.created_at)
        if db.bind.dialect.name == "postgresql"
        else func.datetime(Application.created_at, "+8 hours")
    )
    day = func.date(local_time)
    trend = list(
        db.execute(
            select(day, func.count())
            .where(Application.id.in_(apps))
            .group_by(day)
            .order_by(day)
        ).all()
    )
    return {
        "applications": sum(by_decision.values()),
        "active_vacancies": vacancy_counts.get("approved", 0),
        "pending_approvals": pending,
        "awaiting_review": by_decision.get("not_reviewed", 0),
        "shortlisted": by_decision.get("shortlist", 0),
        "priority_review": by_recommendation.get("priority_review", 0),
        "failed_jobs": jobs.get("failed", 0),
        "processing_jobs": jobs.get("queued", 0) + jobs.get("running", 0),
        "recommendations": by_recommendation,
        "decisions": by_decision,
        "by_vacancy": [
            {"vacancy_id": v, "title": t, "count": n} for v, t, n in by_vacancy
        ],
        "trend": [{"date": str(d), "count": n} for d, n in trend],
    }
