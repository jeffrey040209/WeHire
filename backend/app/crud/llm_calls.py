"""Short SQL operations for accounting; caller owns transactions."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.models import LLMCall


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
