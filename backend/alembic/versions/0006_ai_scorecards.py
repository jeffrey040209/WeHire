"""Immutable AI source snapshots and reviewed proposal application receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0006_ai_scorecards"
down_revision = "0005_background_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("scorecard_applications",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("applied_revision", sa.Integer(), nullable=False),
        sa.Column("applied_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("configuration_id", "applied_revision", name="uq_scorecard_applied_revision"))
    op.create_index("ix_scorecard_applications_deleted_at", "scorecard_applications", ["deleted_at"])
    op.execute("CREATE TRIGGER guard_append_only BEFORE UPDATE OR DELETE ON scorecard_applications FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    # Queue progress is mutable. Source identity, snapshot, requester and retry bound are not.
    op.execute("""CREATE FUNCTION wehire_guard_job_source() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF NEW.payload IS DISTINCT FROM OLD.payload OR NEW.payload_hash IS DISTINCT FROM OLD.payload_hash
          OR NEW.task_type IS DISTINCT FROM OLD.task_type OR NEW.requested_by_id IS DISTINCT FROM OLD.requested_by_id
          OR NEW.vacancy_id IS DISTINCT FROM OLD.vacancy_id OR NEW.application_id IS DISTINCT FROM OLD.application_id
          OR NEW.idempotency_hash IS DISTINCT FROM OLD.idempotency_hash OR NEW.max_attempts IS DISTINCT FROM OLD.max_attempts THEN
          RAISE EXCEPTION 'Job input snapshots are immutable' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
      END $$;""")
    op.execute("CREATE TRIGGER guard_job_source BEFORE UPDATE ON processing_jobs FOR EACH ROW EXECUTE FUNCTION wehire_guard_job_source()")


def downgrade():
    raise RuntimeError("Use a reviewed forward migration; preserve AI provenance and approval history.")
