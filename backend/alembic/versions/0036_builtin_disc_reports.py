"""Custom DISC score provenance and optional separately generated commentary."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0036_builtin_disc_reports"
down_revision = "0035_builtin_disc"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("builtin_disc_reports",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("builtin_disc_submissions.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("mapping", postgresql.JSONB(), nullable=False), sa.Column("scores", postgresql.JSONB(), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT")),
        sa.Column("commentary", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_index("ix_builtin_disc_reports_deleted_at", "builtin_disc_reports", ["deleted_at"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM builtin_disc_reports LIMIT 1")).first():
        raise RuntimeError("Cannot discard saved DISC reports during downgrade")
    op.drop_table("builtin_disc_reports")
