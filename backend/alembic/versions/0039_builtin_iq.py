"""Built-in timed IQ test: the running attempt and the final, server-scored answers."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0039_builtin_iq"
down_revision = "0038_builtin_disc_drafts"
branch_labels = None
depends_on = None


def timestamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table("builtin_iq_submissions",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("questionnaire_id", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        *timestamps(), sa.UniqueConstraint("application_id"))
    op.create_index("ix_builtin_iq_submissions_application_id", "builtin_iq_submissions", ["application_id"])
    op.create_index("ix_builtin_iq_submissions_deleted_at", "builtin_iq_submissions", ["deleted_at"])
    op.create_table("builtin_iq_drafts",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("questionnaire_id", sa.String(64), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        *timestamps(), sa.UniqueConstraint("application_id"))
    op.create_index("ix_builtin_iq_drafts_application_id", "builtin_iq_drafts", ["application_id"])
    op.create_index("ix_builtin_iq_drafts_deleted_at", "builtin_iq_drafts", ["deleted_at"])


def downgrade():
    # Test attempts and results belong to candidates; rolling back would silently discard them.
    bind = op.get_bind()
    for table in ("builtin_iq_submissions", "builtin_iq_drafts"):
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Cannot downgrade while built-in IQ attempts exist; retain candidate data.")
    op.drop_table("builtin_iq_drafts")
    op.drop_table("builtin_iq_submissions")
