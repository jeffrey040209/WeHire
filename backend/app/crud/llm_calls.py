"""Short SQL operations for accounting; caller owns transactions."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.models import LLMCall, LLMRunLog, ProcessingJob, Vacancy


def insert_once(db, values):
    insert=pg_insert if db.bind.dialect.name=="postgresql" else sqlite_insert
    identifier=db.scalar(insert(LLMCall).values(**values).on_conflict_do_nothing(
        index_elements=["job_id","attempt","agent_name","call_number"]).returning(LLMCall.id))
    return identifier


def get(db, identifier, *, lock=False):
    statement=select(LLMCall).where(LLMCall.id==identifier).execution_options(include_deleted=True)
    if lock: statement=statement.with_for_update().execution_options(populate_existing=True)
    return db.scalar(statement)


def for_job(db, job_id):
    return list(db.scalars(select(LLMCall).where(LLMCall.job_id==job_id)
        .execution_options(include_deleted=True).order_by(LLMCall.attempt,LLMCall.call_number,LLMCall.id)))


def open_for_attempt(db, job_id, attempt):
    return list(db.scalars(select(LLMCall).where(LLMCall.job_id==job_id,LLMCall.attempt==attempt,
        LLMCall.status.in_(["started","received"])).with_for_update().execution_options(populate_existing=True)))


def job_vacancy_id(db, job_id):
    return db.scalar(select(ProcessingJob.vacancy_id).where(ProcessingJob.id==job_id))

def lock_vacancy(db, vacancy_id):
    return db.scalar(select(Vacancy).where(Vacancy.id==vacancy_id).with_for_update())

def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)

def assign_values(record, fields, values):
    for field, value in zip(fields, values):
        setattr(record, field, value)

def set_field(record, field, value):
    setattr(record, field, value)


def add_run_log(db, values):
    """Insert the call's debugging payload once; a duplicate callback keeps the first copy."""
    insert=pg_insert if db.bind.dialect.name=="postgresql" else sqlite_insert
    return db.scalar(insert(LLMRunLog).values(**values).on_conflict_do_nothing(
        index_elements=["llm_call_id"]).returning(LLMRunLog.id))


def run_log(db, llm_call_id):
    return db.scalar(select(LLMRunLog).where(LLMRunLog.llm_call_id==llm_call_id))
