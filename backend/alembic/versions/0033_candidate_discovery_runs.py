"""Dedicated provisional discovery runs/results; no historical runs or applications created."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0033_candidate_discovery_runs"
down_revision = "0032_assessment_links"
branch_labels = None
depends_on = None


def timestamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table("candidate_discovery_runs",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("requested_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False), sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("phase", sa.String(24), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("retrieval_job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT")),
        sa.Column("failure_code", sa.String(40)), *timestamps(),
        sa.UniqueConstraint("requested_by_id", "configuration_id", "request_key"),
        sa.CheckConstraint("status IN ('queued','running','ready','failed')", name="discovery_run_status"),
        sa.CheckConstraint("trigger IN ('approval','refresh')", name="discovery_trigger"))
    op.create_index("uq_discovery_active_configuration", "candidate_discovery_runs", ["configuration_id"], unique=True,
        postgresql_where=sa.text("status IN ('queued','running') AND deleted_at IS NULL"))
    op.create_index("uq_discovery_approval_configuration", "candidate_discovery_runs", ["configuration_id"], unique=True,
        postgresql_where=sa.text("trigger = 'approval'"))
    op.create_table("candidate_discovery_results",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("candidate_discovery_runs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False), sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("category", sa.String(24)),
        sa.Column("data", postgresql.JSONB()), sa.Column("failure_code", sa.String(40)), *timestamps(),
        sa.UniqueConstraint("run_id", "candidate_id"),
        sa.UniqueConstraint("run_id", "position", name="uq_discovery_run_position"),
        sa.CheckConstraint("position >= 0 AND position < 10", name="discovery_position"),
        sa.CheckConstraint("status IN ('pending','succeeded','failed','unavailable')", name="discovery_result_status"),
        sa.CheckConstraint("category IS NULL OR category IN ('strong_potential','potential_fit','limited_fit')", name="discovery_category"),
        sa.CheckConstraint("(status = 'succeeded' AND category IS NOT NULL) OR (status <> 'succeeded' AND category IS NULL)", name="discovery_outcome"))
    for table, columns in (("candidate_discovery_runs", ("vacancy_id", "configuration_id", "requested_by_id", "deleted_at")),
                           ("candidate_discovery_results", ("run_id", "deleted_at"))):
        for column in columns: op.create_index(f"ix_{table}_{column}", table, [column])
    # Protect frozen inputs even from direct SQL; progress may advance, terminal results may not change.
    op.execute("""CREATE FUNCTION wehire_guard_discovery() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Discovery history is retained' USING ERRCODE='23514'; END IF;
      IF NEW.snapshot IS DISTINCT FROM OLD.snapshot THEN RAISE EXCEPTION 'Discovery inputs are frozen' USING ERRCODE='23514'; END IF;
      IF TG_TABLE_NAME = 'candidate_discovery_runs' THEN
        IF (NEW.vacancy_id,NEW.configuration_id,NEW.requested_by_id,NEW.trigger,NEW.request_key)
          IS DISTINCT FROM (OLD.vacancy_id,OLD.configuration_id,OLD.requested_by_id,OLD.trigger,OLD.request_key)
        THEN RAISE EXCEPTION 'Discovery identity is frozen' USING ERRCODE='23514'; END IF;
      ELSE
        IF (NEW.run_id,NEW.candidate_id,NEW.position) IS DISTINCT FROM (OLD.run_id,OLD.candidate_id,OLD.position)
          OR OLD.status IN ('succeeded','failed','unavailable')
        THEN RAISE EXCEPTION 'Discovery evaluation is frozen' USING ERRCODE='23514'; END IF;
      END IF;
      RETURN NEW;
    END $$;""")
    for table in ("candidate_discovery_runs", "candidate_discovery_results"):
        op.execute(f"CREATE TRIGGER guard_discovery BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_discovery()")


def downgrade():
    op.drop_table("candidate_discovery_results"); op.drop_table("candidate_discovery_runs")
    op.execute("DROP FUNCTION wehire_guard_discovery()")
