"""Staff-only DISC role fit, stored per application because one DISC result is reused across roles."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0045_disc_role_fit"
down_revision = "0044_external_resume_reupload"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("builtin_disc_role_fits",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("builtin_disc_submissions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("configuration_id", sa.Integer(), sa.ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT")),
        sa.Column("fit", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("application_id", "submission_id"))
    op.create_index("ix_builtin_disc_role_fits_application_id", "builtin_disc_role_fits", ["application_id"])
    op.create_index("ix_builtin_disc_role_fits_deleted_at", "builtin_disc_role_fits", ["deleted_at"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM builtin_disc_role_fits LIMIT 1")).first():
        raise RuntimeError("Cannot discard saved DISC role fits during downgrade")
    op.drop_table("builtin_disc_role_fits")
