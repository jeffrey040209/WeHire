"""Persistent jobs, worker leases, immutable results and reference-only audit events."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_background_jobs"
down_revision = "0004_vacancy_scorecards"
branch_labels = None
depends_on = None


def identifier():
    return sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True)


def fk(name, table, **kwargs):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(table + ".id", ondelete="RESTRICT"), **kwargs)


def stamp(name, **kwargs):
    return sa.Column(name, sa.DateTime(timezone=True), **kwargs)


def timestamps():
    return [stamp("created_at", nullable=False, server_default=sa.func.now()),
            stamp("updated_at", nullable=False, server_default=sa.func.now()), stamp("deleted_at")]


def upgrade():
    op.create_table("worker_presences", identifier(), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        stamp("last_seen_at", nullable=False, server_default=sa.func.now()), stamp("stopped_at"), *timestamps(),
        sa.CheckConstraint("status IN ('running', 'stopping', 'stopped')", name="worker_status"))
    op.create_table("processing_jobs", identifier(), fk("requested_by_id", "users", nullable=False),
        fk("vacancy_id", "vacancies", nullable=False), fk("application_id", "applications"),
        sa.Column("task_type", sa.String(64), nullable=False), sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False), sa.Column("idempotency_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"), sa.Column("max_attempts", sa.Integer(), nullable=False),
        fk("worker_id", "worker_presences"), sa.Column("lease_token_hash", sa.String(64)), sa.Column("failure_code", sa.String(40)),
        stamp("available_at", nullable=False, server_default=sa.func.now()), stamp("lease_expires_at"), stamp("run_deadline_at"),
        stamp("started_at"), stamp("completed_at"), *timestamps(),
        sa.UniqueConstraint("requested_by_id", "vacancy_id", "idempotency_hash", name="uq_job_idempotency_scope"),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="job_status"),
        sa.CheckConstraint("attempts >= 0 AND max_attempts BETWEEN 1 AND 10 AND attempts <= max_attempts", name="job_attempts"),
        sa.CheckConstraint("(status = 'running' AND lease_token_hash IS NOT NULL AND worker_id IS NOT NULL AND lease_expires_at IS NOT NULL AND run_deadline_at IS NOT NULL) OR (status <> 'running' AND lease_token_hash IS NULL AND lease_expires_at IS NULL AND run_deadline_at IS NULL)", name="job_lease"))
    op.create_index("ix_job_queue", "processing_jobs", ["status", "available_at", "id"])
    op.create_index("ix_job_expired_leases", "processing_jobs", ["status", "lease_expires_at"])
    for column in ["requested_by_id", "vacancy_id"]:
        op.create_index("ix_processing_jobs_" + column, "processing_jobs", [column])
    op.create_table("job_results", identifier(), fk("job_id", "processing_jobs", nullable=False, unique=True),
        sa.Column("data", postgresql.JSONB(), nullable=False), *timestamps())
    op.create_table("audit_events", identifier(), fk("actor_user_id", "users"), fk("vacancy_id", "vacancies"),
        fk("application_id", "applications"), fk("configuration_id", "vacancy_configurations"),
        fk("job_id", "processing_jobs"), fk("worker_id", "worker_presences"),
        sa.Column("action", sa.String(64), nullable=False), sa.Column("from_state", sa.String(16)),
        sa.Column("to_state", sa.String(16)), sa.Column("attempt", sa.Integer()), sa.Column("reason_code", sa.String(40)), *timestamps())
    op.create_index("ix_audit_events_job_id", "audit_events", ["job_id"])
    for table in ["worker_presences", "processing_jobs", "job_results", "audit_events"]:
        op.create_index(f"ix_{table}_deleted_at", table, ["deleted_at"])
    op.execute("""CREATE FUNCTION wehire_guard_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN RAISE EXCEPTION 'Workflow records are append-only' USING ERRCODE = '23514'; END $$;""")
    for table in ["job_results", "audit_events"]:
        op.execute(f"CREATE TRIGGER guard_append_only BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")


def downgrade():
    raise RuntimeError("Use a reviewed forward migration; job results and audit history must be retained.")
