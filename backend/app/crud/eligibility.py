"""Append-only answer persistence. Services own authorisation and transactions."""
from sqlalchemy import select
from app.models import ApplicationScreeningContext, EligibilitySubmission, CandidateMandatoryAnswer, VacancyConfiguration, Vacancy


def binding(db,application_id):
    return db.scalar(select(ApplicationScreeningContext).where(ApplicationScreeningContext.application_id==application_id).execution_options(include_deleted=True))

def configuration(db,identifier):
    return db.get(VacancyConfiguration,identifier)

def latest(db,application_id):
    return db.scalar(select(EligibilitySubmission).where(EligibilitySubmission.application_id==application_id).order_by(EligibilitySubmission.sequence.desc()).limit(1))

def history(db,application_id):
    return list(db.scalars(select(EligibilitySubmission).where(EligibilitySubmission.application_id==application_id).order_by(EligibilitySubmission.sequence.desc()).limit(50)))

def answers(db,submission_id):
    return list(db.scalars(select(CandidateMandatoryAnswer).where(CandidateMandatoryAnswer.submission_id==submission_id).order_by(CandidateMandatoryAnswer.question_id)))

def receipt(db,application_id,key):
    return db.scalar(select(EligibilitySubmission).where(EligibilitySubmission.application_id==application_id,EligibilitySubmission.idempotency_key==key).execution_options(include_deleted=True))


def add_record(db, record):
    return db.add(record)

def make_context(**values):
    return ApplicationScreeningContext(**values)


def vacancy_for_application(db, application):
    return db.scalar(select(Vacancy).where(Vacancy.id==application.vacancy_id))

def lock_application_vacancy(db, application):
    return db.scalar(select(Vacancy).where(Vacancy.id==application.vacancy_id).with_for_update().execution_options(populate_existing=True))

def make_answer(**values):
    return CandidateMandatoryAnswer(**values)

def make_submission(**values):
    return EligibilitySubmission(**values)
