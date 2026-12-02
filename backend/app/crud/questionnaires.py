"""Questionnaire persistence; services own transactions and authorisation."""
from sqlalchemy import select
from app.models import ProcessingJob, Questionnaire, QuestionnaireItem

TASKS=("questionnaire.generate","questionnaire.revise")

def recent_jobs(db,vacancy_id,configuration_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.vacancy_id==vacancy_id,
        ProcessingJob.task_type.in_(TASKS),ProcessingJob.payload["configuration_id"].as_integer()==configuration_id)
        .order_by(ProcessingJob.id.desc()).limit(20)))

def sets(db,configuration_id):
    return list(db.scalars(select(Questionnaire).where(Questionnaire.configuration_id==configuration_id).order_by(Questionnaire.id.desc())))

def published(db,configuration_id):
    return db.scalar(select(Questionnaire).where(Questionnaire.configuration_id==configuration_id,Questionnaire.status=="published"))

def get(db,configuration_id,identifier,*,lock=False):
    statement=select(Questionnaire).where(Questionnaire.configuration_id==configuration_id,Questionnaire.id==identifier)
    if lock:statement=statement.with_for_update().execution_options(populate_existing=True)
    return db.scalar(statement)

def by_job(db,job_id):
    return db.scalar(select(Questionnaire).where(Questionnaire.job_id==job_id))

def items(db,questionnaire_id):
    return list(db.scalars(select(QuestionnaireItem).where(QuestionnaireItem.questionnaire_id==questionnaire_id).order_by(QuestionnaireItem.id)))

def add(db,job,snapshot,result):
    record=Questionnaire(job_id=job.id,configuration_id=snapshot.configuration_id,source_revision=snapshot.source_revision,
        created_by=job.requested_by_id,status="draft",stale_at_completion=result.stale_at_completion)
    db.add(record);db.flush()
    positions={}
    for question in result.draft.questions:
        positions[question.rule_id]=positions.get(question.rule_id,0)+1
        db.add(QuestionnaireItem(questionnaire_id=record.id,configuration_id=record.configuration_id,
            rule_id=question.rule_id,kind="question",question=question.question,
            position=positions[question.rule_id],combination=question.combination))
    for flag in result.draft.review_flags:
        db.add(QuestionnaireItem(questionnaire_id=record.id,configuration_id=record.configuration_id,
            rule_id=flag.rule_id,kind="review_flag",review_reason=flag.reason,position=0,combination=None))
    db.flush()
    return record


def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)
