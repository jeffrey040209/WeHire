"""Approved-only discovery and candidate/vacancy ownership persistence."""
from sqlalchemy import func, or_, select
from app.models import Application, Vacancy, VacancyConfiguration, VacancyLifecycle

SAFE_FIELDS = ("title", "jd", "responsibilities", "seniority", "location", "employment_type", "work_mode",
    "min_cgpa", "min_experience_years",
    "salary_min", "salary_max", "salary_currency", "salary_period")

def published():
    # The stable vacancy title may describe a newer draft: project only the latest APPROVED version.
    latest = select(VacancyConfiguration.vacancy_id.label("vacancy_id"),
        func.max(VacancyConfiguration.version).label("version")).where(
        VacancyConfiguration.status=="approved", VacancyConfiguration.deleted_at.is_(None)
    ).group_by(VacancyConfiguration.vacancy_id).subquery()
    return select(VacancyConfiguration).join(Vacancy, Vacancy.id==VacancyConfiguration.vacancy_id).join(
        VacancyLifecycle, VacancyLifecycle.vacancy_id==Vacancy.id).join(latest,
        (latest.c.vacancy_id==Vacancy.id)&(latest.c.version==VacancyConfiguration.version)).where(
        Vacancy.deleted_at.is_(None), VacancyLifecycle.deleted_at.is_(None), VacancyLifecycle.status=="approved",
        VacancyConfiguration.status=="approved", VacancyConfiguration.deleted_at.is_(None))

def page(db, query, limit, offset):
    statement=published()
    if query:
        statement=statement.where(or_(VacancyConfiguration.title.icontains(query,autoescape=True),
            VacancyConfiguration.location.icontains(query,autoescape=True)))
    total=db.scalar(select(func.count()).select_from(statement.subquery()))
    rows=list(db.scalars(statement.order_by(VacancyConfiguration.vacancy_id.desc()).limit(limit).offset(offset)))
    return rows,total

def approved(db, vacancy_id):
    return db.scalar(published().where(VacancyConfiguration.vacancy_id==vacancy_id))

def lock_vacancy(db, vacancy_id):
    return db.scalar(select(Vacancy).where(Vacancy.id==vacancy_id).with_for_update(of=Vacancy).execution_options(populate_existing=True))

def application(db, candidate_id, vacancy_id):
    # The uniqueness constraint includes archived rows. Never silently restore an application.
    return db.scalar(select(Application).where(Application.candidate_user_id==candidate_id,
        Application.vacancy_id==vacancy_id).execution_options(include_deleted=True,populate_existing=True))

def create(db, candidate_id, vacancy_id):
    record=Application(candidate_user_id=candidate_id,vacancy_id=vacancy_id)
    db.add(record)
    db.flush()
    return record
