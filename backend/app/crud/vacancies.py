"""Persistence for vacancy records, assignments and version contents; caller owns transactions."""
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.db.soft_delete import soft_delete
from app.crud import vacancy_access
from app.models import Application, EligibilityRule, ProcessingJob, RatingAnchor, ScreeningCriterion, Vacancy, VacancyAssignment, VacancyConfiguration, VacancyLifecycle


def scoped_vacancy(db: Session, vacancy_id: int, user_id: int, *, lock=False):
    statement = select(Vacancy).where(Vacancy.id == vacancy_id, Vacancy.id.in_(
        select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)))
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return db.scalar(statement)


def vacancy(db: Session, vacancy_id: int, *, lock=False):
    """Any live vacancy, without the staff assignment scope (administrator workflows only)."""
    statement = select(Vacancy).where(Vacancy.id == vacancy_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def list_assigned(db: Session, user_id: int, q: str, status: str | None, limit: int, offset: int):
    statement = select(Vacancy).where(Vacancy.id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)))
    if q:
        statement = statement.where(Vacancy.title.icontains(q, autoescape=True))
    if status:
        statement = statement.where(or_(Vacancy.lifecycle.has(VacancyLifecycle.status == status), ~Vacancy.lifecycle.has()) if status == "draft" else Vacancy.lifecycle.has(VacancyLifecycle.status == status))
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    return list(db.scalars(statement.order_by(Vacancy.id.desc()).limit(limit).offset(offset))), total


def create(db: Session, title: str, creator_id: int, *, is_external=False):
    vacancy = Vacancy(title=title, status="draft")
    vacancy.lifecycle.is_external = is_external
    db.add(vacancy)
    db.flush()
    vacancy_access.vacancy_created(db, vacancy, creator_id)
    return vacancy


def configurations(db: Session, vacancy_id: int):
    return list(db.scalars(select(VacancyConfiguration).where(VacancyConfiguration.vacancy_id == vacancy_id).order_by(VacancyConfiguration.version.desc())))


def configuration(db: Session, vacancy_id: int, identifier: int):
    return db.scalar(select(VacancyConfiguration).where(VacancyConfiguration.id == identifier, VacancyConfiguration.vacancy_id == vacancy_id))


def new_configuration(db: Session, vacancy: Vacancy, actor_id: int, values: dict):
    number = (db.scalar(select(func.max(VacancyConfiguration.version)).where(
        VacancyConfiguration.vacancy_id == vacancy.id).execution_options(include_deleted=True)) or 0) + 1
    record = VacancyConfiguration(vacancy_id=vacancy.id, version=number, created_by=actor_id, **values)
    db.add(record)
    db.flush()
    return record


def has_applications(db: Session, vacancy_id: int):
    """Any application, candidate or uploaded resume; removed ones (soft-deleted) do not count."""
    return db.scalar(select(Application.id).where(Application.vacancy_id == vacancy_id).limit(1)) is not None


def has_active_job(db: Session, vacancy_id: int):
    return db.scalar(select(ProcessingJob.id).where(ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.status.in_(["queued", "running"])).limit(1)) is not None


def clear_rules(db: Session, record):
    for rule in rules(db, record.id):
        soft_delete(db, rule)
    record.revision += 1
    db.flush()


def set_external(vacancy: Vacancy, value: bool):
    if vacancy.lifecycle is None:
        vacancy.status = vacancy.status  # creates the lifecycle row with the current status
    vacancy.lifecycle.is_external = value


def rules(db: Session, config_id: int):
    return list(db.scalars(select(EligibilityRule).where(EligibilityRule.configuration_id == config_id).order_by(EligibilityRule.position, EligibilityRule.id)))


def criteria(db: Session, config_id: int):
    return list(db.scalars(select(ScreeningCriterion).where(ScreeningCriterion.configuration_id == config_id).order_by(ScreeningCriterion.position, ScreeningCriterion.id)))


def anchors(db: Session, criterion_id: int):
    return list(db.scalars(select(RatingAnchor).where(RatingAnchor.criterion_id == criterion_id).order_by(RatingAnchor.rating, RatingAnchor.id)))


def add_contents(db: Session, config_id: int, mandatory_rules: list, weighted_criteria: list):
    for position, rule in enumerate(mandatory_rules):
        db.add(EligibilityRule(configuration_id=config_id, position=position, **rule))
    for position, item in enumerate(weighted_criteria):
        values = dict(item)
        rating_anchors = values.pop("anchors")
        record = ScreeningCriterion(configuration_id=config_id, position=position, **values)
        db.add(record)
        db.flush()
        db.add_all([RatingAnchor(criterion_id=record.id, **anchor) for anchor in rating_anchors])
    db.flush()


def replace_contents(db: Session, record, values, mandatory_rules, weighted_criteria):
    for rule in rules(db, record.id):
        soft_delete(db, rule)
    for criterion in criteria(db, record.id):
        for anchor in anchors(db, criterion.id):
            soft_delete(db, anchor)
        soft_delete(db, criterion)
    for key, value in values.items():
        setattr(record, key, value)
    record.revision += 1
    db.flush()
    add_contents(db, record.id, mandatory_rules, weighted_criteria)


def mark_approved(vacancy, record, actor_id, approved_at):
    record.status, record.approved_by, record.approved_at = "approved", actor_id, approved_at
    record.revision += 1
    vacancy.title, vacancy.status = record.title, "approved"


def discard(db: Session, record):
    soft_delete(db, record)
    # Sessions run with autoflush off: write deleted_at now so later reads in this request (the vacancy view,
    # "was this the only version?") no longer return the discarded draft.
    db.flush()


def archive_record(db: Session, vacancy):
    soft_delete(db, vacancy)


def set_intake_closed_at(vacancy, closed_at):
    vacancy.lifecycle.intake_closed_at = closed_at


def archive(vacancy):
    vacancy.status = "archived"


def save_brief(db: Session, vacancy, record, values: dict, *, invalidate_scorecard: bool):
    if vacancy.status == "draft":
        vacancy.title = values["title"]
    if invalidate_scorecard:
        replace_contents(db, record, values, [], [])
    else:
        # Saves that leave role context unchanged (e.g. a salary-only edit) keep the existing scorecard.
        for key, value in values.items():
            setattr(record, key, value)
        record.revision += 1
        db.flush()


def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)
