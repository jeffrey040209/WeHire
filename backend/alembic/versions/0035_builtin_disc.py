"""Store complete built-in DISC answers; no invented scoring or historical rewrites."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0035_builtin_disc"
down_revision = "0034_application_reapplication"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("builtin_disc_submissions",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("questionnaire_id", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("questionnaire", postgresql.JSONB(), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("application_id"))
    op.create_index("ix_builtin_disc_submissions_application_id", "builtin_disc_submissions", ["application_id"])
    op.create_index("ix_builtin_disc_submissions_deleted_at", "builtin_disc_submissions", ["deleted_at"])


def downgrade():
    # Submitted answers are retained; rolling back would discard candidate responses.
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM builtin_disc_submissions LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while built-in DISC responses exist; retain candidate data.")
    op.drop_table("builtin_disc_submissions")
