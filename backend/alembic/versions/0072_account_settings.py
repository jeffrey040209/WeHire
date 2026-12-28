"""Account settings: job title, department and photo; the device each session signed in from; notification choices.

staff_notification_states gains seen_at (when staff last looked at interview, feedback and decision notifications;
new applications keep their ID marker) and muted (the notification kinds a staff member turned off). Existing rows
take their last update as seen_at, so turning this on does not flood anyone with old items.

Revision ID: 0072_account_settings
Revises: 0071_discovery_person_key
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0072_account_settings"
down_revision = "0071_discovery_person_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("job_title", sa.String(120), nullable=True))
    op.add_column("users", sa.Column("department", sa.String(120), nullable=True))
    op.add_column("sessions", sa.Column("user_agent", sa.String(300), nullable=True))
    op.add_column("staff_notification_states", sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("staff_notification_states", sa.Column("muted", postgresql.JSONB(), nullable=False,
                                                         server_default=sa.text("'[]'::jsonb")))
    op.execute("UPDATE staff_notification_states SET seen_at = updated_at")
    op.create_table(
        "account_photos",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_account_photos_deleted_at", "account_photos", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_account_photos_deleted_at", table_name="account_photos")
    op.drop_table("account_photos")
    op.drop_column("staff_notification_states", "muted")
    op.drop_column("staff_notification_states", "seen_at")
    op.drop_column("sessions", "user_agent")
    op.drop_column("users", "department")
    op.drop_column("users", "job_title")
