"""Approved-only discovery and candidate/vacancy ownership persistence."""
from sqlalchemy import exists, func, or_, select
from app.crud.application_policy import latest_application
from app.models import Application, EligibilityRule, Questionnaire, Vacancy, VacancyConfiguration, VacancyLifecycle

SAFE_FIELDS = ("title", "jd", "responsibilities", "seniority", "location", "employment_type", "work_mode",
    "min_cgpa", "min_experience_years",
    "salary_min", "salary_max", "salary_currency", "salary_period", "levels")

def published():
    # The stable vacancy title may describe a newer draft: project only the latest APPROVED version.
    latest = select(VacancyConfiguration.vacancy_id.label("vacancy_id"),
        func.max(VacancyConfiguration.version).label("version")).where(
        VacancyConfiguration.status=="approved", VacancyConfiguration.deleted_at.is_(None)
    ).group_by(VacancyConfiguration.vacancy_id).subquery()
    return select(VacancyConfiguration).join(Vacancy, Vacancy.id==VacancyConfiguration.vacancy_id).join(
        VacancyLifecycle, VacancyLifecycle.vacancy_id==Vacancy.id).join(latest,
        (latest.c.vacancy_id==Vacancy.id)&(latest.c.version==VacancyConfiguration.version)).where(
        Vacancy.deleted_at.is_(None), VacancyLifecycle.deleted_at.is_(None), VacancyLifecycle.status=="approved", VacancyLifecycle.is_external.is_(False),
        VacancyConfiguration.status=="approved", VacancyConfiguration.deleted_at.is_(None))

def page(db, query, limit, offset):
    statement=accepting()
    if query:
        statement=statement.where(or_(VacancyConfiguration.title.icontains(query,autoescape=True),
            VacancyConfiguration.location.icontains(query,autoescape=True)))
    total=db.scalar(select(func.count()).select_from(statement.subquery()))
    rows=list(db.scalars(statement.order_by(VacancyConfiguration.vacancy_id.desc()).limit(limit).offset(offset)))
    return rows,total

def approved(db, vacancy_id):
    return db.scalar(published().where(VacancyConfiguration.vacancy_id==vacancy_id))

def visible_for_intake():
    """Approved roles are visible only when any mandatory questions are published."""
    rules = exists().where(EligibilityRule.configuration_id==VacancyConfiguration.id, EligibilityRule.deleted_at.is_(None))
    questions = exists().where(Questionnaire.configuration_id==VacancyConfiguration.id,
        Questionnaire.status=="published", Questionnaire.deleted_at.is_(None))
    return published().where(or_(~rules, questions))

def detail(db, vacancy_id):
    statement = visible_for_intake().add_columns(VacancyLifecycle.intake_closed_at.is_not(None)).where(
        VacancyConfiguration.vacancy_id == vacancy_id)
    return db.execute(statement).one_or_none()

def accepting():
    return visible_for_intake().where(VacancyLifecycle.intake_closed_at.is_(None))

def open_for_applications(db, vacancy_id):
    return db.scalar(accepting().where(VacancyConfiguration.vacancy_id==vacancy_id))

def lock_vacancy(db, vacancy_id):
    return db.scalar(select(Vacancy).where(Vacancy.id==vacancy_id).with_for_update(of=Vacancy).execution_options(populate_existing=True))

def application(db, candidate_id, vacancy_id):
    return latest_application(db, candidate_id, vacancy_id)


def create(db, candidate_id, vacancy_id, *, created_at=None):
    record=Application(candidate_user_id=candidate_id,vacancy_id=vacancy_id, **({"created_at":created_at} if created_at else {}))
    db.add(record)
    db.flush()
    return record
