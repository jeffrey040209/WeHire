"""Append-only quality validation results for screening recommendations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0029_quality_validation"
down_revision = "0028_staff_assistant_agent_name"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "screening_validations",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True, nullable=False),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("recommendation_id", sa.Integer(), sa.ForeignKey("screening_recommendations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("rerun_target", sa.String(16), nullable=True),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("verdict IN ('passed','warnings','manual_review')", name="validation_verdict"),
        sa.CheckConstraint("rerun_target IS NULL OR rerun_target IN ('matching','recommendation')", name="validation_rerun_target"),
        sa.CheckConstraint("round IN (0,1)", name="validation_round"),
    )
    for field in ("application_id", "recommendation_id", "deleted_at"):
        op.create_index(f"ix_screening_validations_{field}", "screening_validations", [field])
    op.execute("CREATE TRIGGER guard_screening_validations_history BEFORE UPDATE OR DELETE ON screening_validations "
               "FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")


def downgrade():
    op.drop_table("screening_validations")
