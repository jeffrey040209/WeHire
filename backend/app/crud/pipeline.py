from sqlalchemy import select, or_, and_
from app.models.pipeline import RecruitmentRun
from app.models import RecruitmentRun, VacancyAssignment, User, Document, ProcessingJob

def by_scope(db,key):
    return db.scalar(select(RecruitmentRun).where(RecruitmentRun.scope_key==key).with_for_update())

def for_vacancy(db,vacancy_id):
    return list(db.scalars(select(RecruitmentRun).where(RecruitmentRun.vacancy_id==vacancy_id).order_by(RecruitmentRun.id.desc()).limit(100)))


def add_record(db, record):
    return db.add(record)

def assigned_active_user_ids(db, application):
    return db.scalars(select(User.id).join(VacancyAssignment,VacancyAssignment.user_id==User.id).where(
            VacancyAssignment.vacancy_id==application.vacancy_id,User.is_active.is_(True)).order_by(User.id))

def document_for_run(db, run):
    return db.get(Document,run.document_id)

def lock_run(db, run):
    return db.scalar(select(RecruitmentRun).where(RecruitmentRun.id==run.id).with_for_update().execution_options(populate_existing=True))

def run_for_job(db, job):
    return db.scalar(select(RecruitmentRun).where(or_(RecruitmentRun.stage_job_id==job.id,
        and_(RecruitmentRun.kind=='vacancy', RecruitmentRun.state['interview_job_id'].as_integer()==job.id))).with_for_update())

def document_for_job(db, job):
    return db.get(Document,job.payload['document_id'])

def document_for_summary(db, run):
    return db.get(Document,run.document_id)

def make_run(**values):
    return RecruitmentRun(**values)

def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)


def lock_scoped_run(db, run_id, vacancy_id):
    return db.scalar(select(RecruitmentRun).where(RecruitmentRun.id==run_id,RecruitmentRun.vacancy_id==vacancy_id).with_for_update())


def active_configuration_jobs(db, vacancy_id, configuration_id):
    return list(db.scalars(select(ProcessingJob).where(
        ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.application_id.is_(None),
        ProcessingJob.payload["configuration_id"].as_integer() == configuration_id,
        ProcessingJob.status.in_(["queued", "running"]),
        ProcessingJob.deleted_at.is_(None))))


def newer_succeeded(db, application_id, task_type, after_id):
    return db.scalar(select(ProcessingJob).where(ProcessingJob.application_id==application_id,
        ProcessingJob.task_type==task_type, ProcessingJob.status=='succeeded', ProcessingJob.id>after_id)
        .order_by(ProcessingJob.id.desc()).limit(1))
