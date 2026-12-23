"""Technical interview question bank: per vacancy, level and technical criterion, the same for every candidate."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0060_interview_question_banks"
down_revision = "0059_interview_scorecards"
branch_labels = None
depends_on = None


def upgrade():
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "interview_question_banks",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("level", sa.String(16), nullable=False, server_default=""),
        sa.Column("criterion_key", sa.String(16), nullable=False),
        sa.Column("criterion_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("criterion_description", sa.Text(), nullable=False, server_default=""),
        sa.Column("questions", json, nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT")),
        sa.Column("updated_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("vacancy_id", "level", "criterion_key", name="uq_interview_question_bank"),
    )
    op.create_index("ix_interview_question_banks_vacancy_id", "interview_question_banks", ["vacancy_id"])
    op.create_index("ix_interview_question_banks_deleted_at", "interview_question_banks", ["deleted_at"])


def downgrade():
    op.drop_table("interview_question_banks")
