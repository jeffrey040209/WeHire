"""Drafting persistence only. Caller owns transactions and authorisation."""
from sqlalchemy import select
from app.models.drafting import InterviewQuestionSet, VacancyDraftApplication
from app.models.workflow import ProcessingJob

TASKS = ("vacancy.generate", "vacancy.revise", "interview.generate", "interview.revise")


def recent(db, vacancy_id, config_id, kind):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.payload["configuration_id"].as_integer() == config_id,
        ProcessingJob.task_type.in_((f"{kind}.generate", f"{kind}.revise")))
        .order_by(ProcessingJob.id.desc()).limit(20)))


def receipt(db, job_id):
    return db.scalar(select(VacancyDraftApplication).where(VacancyDraftApplication.job_id == job_id))


def question_set(db, job_id):
    return db.scalar(select(InterviewQuestionSet).where(InterviewQuestionSet.job_id == job_id))


def create_receipt(db, **values):
    row = VacancyDraftApplication(**values)
    db.add(row)
    db.flush()
    return row


def create_set(db, **values):
    row = InterviewQuestionSet(**values)
    db.add(row)
    db.flush()
    return row


def save_set(row, user_id, timestamp):
    row.saved_by, row.saved_at = user_id, timestamp


def sets_for(db, config_id, limit=20):
    """Interview question sets generated for one configuration, newest first."""
    return list(db.scalars(select(InterviewQuestionSet).where(InterviewQuestionSet.configuration_id == config_id)
        .order_by(InterviewQuestionSet.id.desc()).limit(limit)))
