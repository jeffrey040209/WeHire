"""AI vacancy draft receipts and interview question-set history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0019_ai_drafting"
down_revision = "0018_vacancy_context"
branch_labels = None
depends_on = None


def timestamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table("vacancy_draft_applications",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("applied_revision", sa.Integer(), nullable=False),
        sa.Column("applied_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), *timestamps())
    op.create_index("ix_vacancy_draft_applications_deleted_at", "vacancy_draft_applications", ["deleted_at"])
    op.create_table("interview_question_sets",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT")),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("saved_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("saved_at", sa.DateTime(timezone=True)), *timestamps())
    op.create_index("ix_interview_question_sets_configuration_id", "interview_question_sets", ["configuration_id"])
    op.create_index("ix_interview_question_sets_deleted_at", "interview_question_sets", ["deleted_at"])
    op.execute("CREATE TRIGGER guard_vacancy_draft_receipts BEFORE UPDATE OR DELETE ON vacancy_draft_applications FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    op.execute("""CREATE FUNCTION wehire_guard_interview_set() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Interview history is immutable' USING ERRCODE='23514'; END IF;
      IF ROW(NEW.job_id,NEW.configuration_id,NEW.application_id,NEW.data,NEW.deleted_at)
         IS DISTINCT FROM ROW(OLD.job_id,OLD.configuration_id,OLD.application_id,OLD.data,OLD.deleted_at)
         OR (OLD.saved_by IS NOT NULL AND ROW(NEW.saved_by,NEW.saved_at) IS DISTINCT FROM ROW(OLD.saved_by,OLD.saved_at))
      THEN RAISE EXCEPTION 'Interview history is immutable' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_interview_history BEFORE UPDATE OR DELETE ON interview_question_sets FOR EACH ROW EXECUTE FUNCTION wehire_guard_interview_set()")


def downgrade():
    raise RuntimeError("Preserve drafting history; use a reviewed forward migration")
