"""Keep unfinished built-in DISC answers so candidates can resume after signing out."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0038_builtin_disc_drafts"
down_revision = "0037_assistant_actions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("builtin_disc_drafts",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("questionnaire_id", sa.String(64), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("application_id"))
    op.create_index("ix_builtin_disc_drafts_application_id", "builtin_disc_drafts", ["application_id"])
    op.create_index("ix_builtin_disc_drafts_deleted_at", "builtin_disc_drafts", ["deleted_at"])


def downgrade():
    # Unfinished answers belong to candidates; rolling back would silently discard them.
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM builtin_disc_drafts WHERE deleted_at IS NULL LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while unfinished DISC answers exist; retain candidate data.")
    op.drop_table("builtin_disc_drafts")
