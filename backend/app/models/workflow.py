"""PostgreSQL-backed jobs, fenced execution, immutable results and audit references."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, JSON, String, UniqueConstraint, event, inspect, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base, SoftDeleteMixin


class WorkerPresence(SoftDeleteMixin, Base):
    __tablename__ = "worker_presences"
    __table_args__ = (CheckConstraint("status IN ('running', 'stopping', 'stopped')", name="worker_status"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="running", server_default="running")
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), sort_order=900)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)


class ProcessingJob(SoftDeleteMixin, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        UniqueConstraint("requested_by_id", "vacancy_id", "idempotency_hash", name="uq_job_idempotency_scope"),
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="job_status"),
        CheckConstraint("attempts >= 0 AND max_attempts BETWEEN 1 AND 10 AND attempts <= max_attempts", name="job_attempts"),
        CheckConstraint("(status = 'running' AND lease_token_hash IS NOT NULL AND worker_id IS NOT NULL AND lease_expires_at IS NOT NULL AND run_deadline_at IS NOT NULL) OR (status <> 'running' AND lease_token_hash IS NULL AND lease_expires_at IS NULL AND run_deadline_at IS NULL)", name="job_lease"),
        CheckConstraint("(task_type IN ('library.index','assistant.chat','salary.market') AND vacancy_id IS NULL AND application_id IS NULL) OR (task_type NOT IN ('library.index','assistant.chat','salary.market') AND vacancy_id IS NOT NULL)", name="job_domain_scope"),
        Index("uq_library_job_request", "requested_by_id", "idempotency_hash", unique=True,
              postgresql_where=text("vacancy_id IS NULL"),
              sqlite_where=text("vacancy_id IS NULL")),
        Index("ix_job_queue", "status", "available_at", "id"),
        Index("ix_job_expired_leases", "status", "lease_expires_at"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    vacancy_id: Mapped[int | None] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"))
    task_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    payload_hash: Mapped[str] = mapped_column(String(64))
    idempotency_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer)
    worker_id: Mapped[int | None] = mapped_column(ForeignKey("worker_presences.id", ondelete="RESTRICT"))
    lease_token_hash: Mapped[str | None] = mapped_column(String(64))
    failure_code: Mapped[str | None] = mapped_column(String(40))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), sort_order=900)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)
    run_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=902)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=903)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=904)


class JobResult(SoftDeleteMixin, Base):
    __tablename__ = "job_results"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))


class AuditEvent(SoftDeleteMixin, Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    vacancy_id: Mapped[int | None] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"))
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"))
    configuration_id: Mapped[int | None] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), index=True)
    worker_id: Mapped[int | None] = mapped_column(ForeignKey("worker_presences.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(64))
    from_state: Mapped[str | None] = mapped_column(String(16))
    to_state: Mapped[str | None] = mapped_column(String(16))
    attempt: Mapped[int | None] = mapped_column(Integer)
    reason_code: Mapped[str | None] = mapped_column(String(40))
    # Value-free per-attempt failure diagnostic (app.workers.diagnostics); never exception text.
    diagnostic: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


@event.listens_for(Session, "before_flush")
def immutable_workflow_records(db, flush_context, instances):
    for record in db.dirty:
        if isinstance(record, ProcessingJob) and inspect(record).persistent:
            source_fields = ("payload", "payload_hash", "task_type", "requested_by_id", "vacancy_id",
                             "application_id", "idempotency_hash", "max_attempts")
            if any(inspect(record).attrs[key].history.has_changes() for key in source_fields):
                raise ValueError("Job input snapshots are immutable")
    # PostgreSQL triggers also cover bulk SQL; this covers normal ORM use in tests.
    for record in list(db.dirty) + list(db.deleted):
        if isinstance(record, (AuditEvent, JobResult)) and inspect(record).persistent and (record in db.deleted or db.is_modified(record)):
            raise ValueError("Audit events and job results are append-only")
