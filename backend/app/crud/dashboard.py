"""Assignment-scoped, unpaginated database aggregates; no LLM arithmetic."""

from sqlalchemy import select, func
from app.models import Vacancy, VacancyAssignment, Application, ProcessingJob, ScreeningDecision
from app.models.interview import Interview
from app.models.offer import Offer
from app.models.vacancy import VacancyConfiguration, VacancyLifecycle
from app.crud.application_overview import labels, contradicted_applications


def assigned_ids(user_id):
    return (
        select(VacancyAssignment.vacancy_id)
        .join(Vacancy, Vacancy.id == VacancyAssignment.vacancy_id)
        .where(VacancyAssignment.user_id == user_id)
    )


def active_ids(user_id):
    """Assigned vacancies that are live (approved); drafts and archived roles stay off the dashboard."""
    return (
        select(VacancyAssignment.vacancy_id)
        .join(Vacancy, Vacancy.id == VacancyAssignment.vacancy_id)
        .join(VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id)
        .where(VacancyAssignment.user_id == user_id, VacancyLifecycle.status == "approved")
    )


def is_active(db, user_id, identifier):
    return db.scalar(select(func.count()).where(VacancyAssignment.vacancy_id == identifier,
        VacancyAssignment.vacancy_id.in_(active_ids(user_id)))) > 0


def vacancies(db, user_id, identifier=None):
    query = select(Vacancy).where(Vacancy.id.in_(assigned_ids(user_id)))
    if identifier is not None:
        query = query.where(Vacancy.id == identifier)
    return list(db.scalars(query.order_by(Vacancy.id)))


def scope(user_id, start, end, identifier=None):
    """(vacancy ids, application ids): the live vacancies in view and their applications submitted in the period."""
    ids = (
        active_ids(user_id)
        if identifier is None
        else select(Vacancy.id).where(
            Vacancy.id == identifier, Vacancy.id.in_(active_ids(user_id))
        )
    )
    apps = select(Application.id).where(
        Application.vacancy_id.in_(ids),
        Application.created_at >= start,
        Application.created_at < end,
    )
    return ids, apps


def funnel_rows(db, user_id, start, end, identifier=None):
    """The period's applications ever shortlisted, their interviews that were not cancelled, and their offers that
    were sent, as {application_id: status}."""
    _, apps = scope(user_id, start, end, identifier)
    shortlisted = set(db.scalars(select(ScreeningDecision.application_id).where(
        ScreeningDecision.application_id.in_(apps), ScreeningDecision.outcome == "shortlist")))
    interviews = list(db.scalars(select(Interview).where(
        Interview.application_id.in_(apps), Interview.status != "cancelled")))
    offers = dict(db.execute(select(Offer.application_id, Offer.status).where(
        Offer.application_id.in_(apps), Offer.sent_at.is_not(None))).all())
    return shortlisted, interviews, offers


def upcoming(db, user_id, since, until, identifier=None):
    """Interviews on the live vacancies in view starting between since and until, soonest first."""
    ids, _ = scope(user_id, since, until, identifier)
    return db.execute(select(Interview, Application, Vacancy)
        .join(Application, Application.id == Interview.application_id)
        .join(Vacancy, Vacancy.id == Interview.vacancy_id)
        .where(Interview.vacancy_id.in_(ids), Interview.status != "cancelled",
               Interview.starts_at >= since, Interview.starts_at < until)
        .order_by(Interview.starts_at, Interview.id).limit(30)).all()


def metrics(db, user_id, start, end, identifier=None):
    ids, apps = scope(user_id, start, end, identifier)

    def groups(expression):
        return dict(
            db.execute(
                select(expression, func.count())
                .select_from(Application)
                .where(Application.id.in_(apps))
                .group_by(expression)
            ).all()
        )

    recommendation, decision = labels(contradicted_applications(db, apps))
    by_recommendation = groups(recommendation)
    by_decision = groups(decision)
    active = db.scalar(select(func.count()).select_from(Vacancy).where(Vacancy.id.in_(ids))) or 0
    # Drafts awaiting approval are the one count that looks beyond live vacancies: they are the
    # staff's to-do list for getting a role live. Archived vacancies never count.
    archived = select(VacancyLifecycle.vacancy_id).where(VacancyLifecycle.status == "archived")
    pending = (
        db.scalar(
            select(func.count())
            .select_from(VacancyConfiguration)
            .where(
                VacancyConfiguration.vacancy_id.in_(
                    assigned_ids(user_id) if identifier is None else ids
                ),
                VacancyConfiguration.vacancy_id.not_in(archived),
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
    def busiest(expression):
        """Per category, the vacancy holding most matching applications, so links land where they are."""
        rows = db.execute(
            select(expression, Application.vacancy_id, func.count())
            .where(Application.id.in_(apps))
            .group_by(expression, Application.vacancy_id)
            .order_by(func.count().desc(), Application.vacancy_id)
        ).all()
        best = {}
        for key, vacancy_id, _ in rows:
            best.setdefault(key, vacancy_id)
        return best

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
        "active_vacancies": active,
        "pending_approvals": pending,
        "awaiting_review": by_decision.get("not_reviewed", 0),
        "shortlisted": by_decision.get("shortlist", 0),
        "priority_review": by_recommendation.get("priority_review", 0),
        # Applications whose resume could not be read or screened: the same ones the Applications page
        # lists under "Processing issue", where staff retry them. Other failed jobs (interview prep sheets,
        # discovery searches) show on their own pages.
        "processing_issues": by_recommendation.get("processing_issue", 0),
        "processing_jobs": jobs.get("queued", 0) + jobs.get("running", 0),
        "recommendations": by_recommendation,
        "decisions": by_decision,
        "by_vacancy": [
            {"vacancy_id": v, "title": t, "count": n} for v, t, n in by_vacancy
        ],
        "trend": [{"date": str(d), "count": n} for d, n in trend],
        "link_vacancy": {"recommendation": busiest(recommendation), "decision": busiest(decision)},
    }
