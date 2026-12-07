"""Domain persistence only; callers own short transactions and workflow decisions."""
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.models import Application, AuditEvent, JobResult, ProcessingJob, User, Vacancy, VacancyAssignment, WorkerPresence
from datetime import UTC, datetime


def by_key(db, user_id, vacancy_id, key_hash):
    return db.scalar(select(ProcessingJob).where(ProcessingJob.requested_by_id == user_id,
        ProcessingJob.vacancy_id == vacancy_id, ProcessingJob.idempotency_hash == key_hash)
        .execution_options(include_deleted=True))


def clock(db):
    # A fresh DB clock AFTER row acquisition avoids clock skew and lock-wait races.
    return db.scalar(select(func.clock_timestamp())) if db.bind.dialect.name == "postgresql" else datetime.now(UTC)


def scoped_vacancy(db, user_id, vacancy_id):
    return db.scalar(select(Vacancy).where(Vacancy.id == vacancy_id, Vacancy.id.in_(
        select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id))))


def application(db, identifier, vacancy_id):
    return db.scalar(select(Application).where(Application.id == identifier, Application.vacancy_id == vacancy_id))


def get(db, identifier, *, lock=False):
    query = select(ProcessingJob).where(ProcessingJob.id == identifier)
    return db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)


def insert_once(db, values):
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    identifier = db.scalar(insert(ProcessingJob).values(**values).on_conflict_do_nothing(
        index_elements=["requested_by_id", "vacancy_id", "idempotency_hash"] if values["vacancy_id"] is not None else ["requested_by_id", "idempotency_hash"],
        **({"index_where": ProcessingJob.vacancy_id.is_(None)} if values["vacancy_id"] is None else {})).returning(ProcessingJob.id))
    if identifier is not None:
        return get(db, identifier), True
    row = db.scalar(select(ProcessingJob).where(ProcessingJob.requested_by_id == values["requested_by_id"],
        ProcessingJob.vacancy_id == values["vacancy_id"], ProcessingJob.idempotency_hash == values["idempotency_hash"])
        .execution_options(include_deleted=True))
    return row, False


def next_due(db):
    return db.scalar(select(ProcessingJob).where(ProcessingJob.status == "queued",
        ProcessingJob.available_at <= clock(db), ProcessingJob.attempts < ProcessingJob.max_attempts)
        .order_by(ProcessingJob.available_at, ProcessingJob.id).with_for_update(skip_locked=True).limit(1))


def expired(db, limit=100):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.status == "running",
        ProcessingJob.lease_expires_at <= clock(db)).order_by(ProcessingJob.lease_expires_at, ProcessingJob.id)
        .with_for_update(skip_locked=True).limit(limit)))


def result(db, job_id):
    return db.scalar(select(JobResult).where(JobResult.job_id == job_id).execution_options(include_deleted=True))


def add_result(db, job_id, data):
    db.add(JobResult(job_id=job_id, data=data))


def events(db, job_id):
    return list(reversed(list(db.scalars(select(AuditEvent).where(AuditEvent.job_id == job_id)
        .order_by(AuditEvent.id.desc()).limit(50)))))


def user(db, identifier):
    return db.scalar(select(User).where(User.id == identifier, User.is_active.is_(True)))


def register_worker(db, name):
    row = WorkerPresence(name=name, status="running", last_seen_at=clock(db))
    db.add(row); db.flush()
    return row


def worker(db, identifier):
    return db.scalar(select(WorkerPresence).where(WorkerPresence.id == identifier))


def touch_worker(db, identifier, *, stopping=False):
    row = worker(db, identifier)
    if row is None or row.status == "stopped":
        return False
    row.last_seen_at = clock(db)
    if stopping:
        row.status = "stopping"
    return True


def stop_worker(db, identifier):
    row = worker(db, identifier)
    if row:
        row.status, row.stopped_at = "stopped", clock(db)


def lock_job_vacancy(db, candidate):
    return db.scalar(select(Vacancy).where(Vacancy.id == candidate.vacancy_id).with_for_update())

def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)

def assign_values(record, fields, values):
    for field, value in zip(fields, values):
        setattr(record, field, value)
