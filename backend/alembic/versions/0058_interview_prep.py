"""Interview prep sheet: AI follow-up questions for an application's weakest criteria, editable by staff."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0058_interview_prep"
down_revision = "0057_interviews"
branch_labels = None
depends_on = None


def upgrade():
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "interview_preps",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("screening_result_id", sa.Integer(), sa.ForeignKey("screening_results.id", ondelete="RESTRICT")),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT")),
        sa.Column("gaps", json, nullable=False),
        sa.Column("edited_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("generated_at", sa.DateTime(timezone=True)),
        sa.Column("edited_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_interview_preps_deleted_at", "interview_preps", ["deleted_at"])


def downgrade():
    op.drop_table("interview_preps")
