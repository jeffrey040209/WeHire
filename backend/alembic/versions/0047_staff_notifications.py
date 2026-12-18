"""Per-staff read marker for new-application notifications."""
from alembic import op
import sqlalchemy as sa

revision = "0047_staff_notifications"
down_revision = "0046_external_assessment_invites"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "staff_notification_states",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("applications_seen_id", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_staff_notification_states_deleted_at", "staff_notification_states", ["deleted_at"])


def downgrade():
    op.drop_table("staff_notification_states")
