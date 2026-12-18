"""One account-free assessment invite per external application."""
from alembic import op
import sqlalchemy as sa

revision = "0046_external_assessment_invites"
down_revision = "0045_disc_role_fit"
branch_labels = None
depends_on = None

SUBMISSIONS = ("builtin_disc_submissions", "builtin_iq_submissions")


def upgrade():
    op.create_table(
        "external_assessment_invites",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"),
                  nullable=False, unique=True),
        sa.Column("token", sa.String(43), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_external_assessment_invites_deleted_at", "external_assessment_invites", ["deleted_at"])
    for table in SUBMISSIONS:
        op.alter_column(table, "submitted_by", existing_type=sa.Integer(), nullable=True)


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM external_assessment_invites LIMIT 1")).first():
        raise RuntimeError("Cannot discard saved external assessment invites during downgrade")
    for table in SUBMISSIONS:
        op.alter_column(table, "submitted_by", existing_type=sa.Integer(), nullable=False)
    op.drop_table("external_assessment_invites")
