"""Interviews for shortlisted applications, staff Google connections and email signatures."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0057_interviews"
down_revision = "0056_vacancy_intake"
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ]


def upgrade():
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "interviews",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("round_name", sa.String(80), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("meeting_link", sa.String(500)),
        sa.Column("location", sa.String(300)),
        sa.Column("interviewers", json, nullable=False),
        sa.Column("documents", json, nullable=False),
        sa.Column("documents_due", sa.Date()),
        sa.Column("additional_info", sa.Text(), server_default="", nullable=False),
        sa.Column("preparation", json, nullable=False),
        sa.Column("agenda", json, nullable=False),
        sa.Column("status", sa.String(16), server_default="scheduled", nullable=False),
        sa.Column("pending_email", sa.String(16)),
        sa.Column("sequence", sa.Integer(), server_default="0", nullable=False),
        sa.Column("calendar_event_id", sa.String(1024)),
        sa.Column("calendar_owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("gmail_draft_id", sa.String(200)),
        sa.Column("gmail_owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("invite_sent_at", sa.DateTime(timezone=True)),
        sa.Column("documents_received_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.CheckConstraint("mode IN ('online', 'in_person')", name="interview_mode"),
        sa.CheckConstraint("status IN ('scheduled', 'cancelled')", name="interview_status"),
        sa.CheckConstraint("pending_email IS NULL OR pending_email IN ('invite', 'reschedule', 'cancel')", name="interview_pending_email"),
        sa.CheckConstraint("duration_minutes BETWEEN 15 AND 480", name="interview_duration"),
    )
    op.create_index("ix_interviews_application_id", "interviews", ["application_id"])
    op.create_index("ix_interviews_vacancy_starts", "interviews", ["vacancy_id", "starts_at"])
    op.create_index("ix_interviews_deleted_at", "interviews", ["deleted_at"])

    op.create_table(
        "google_connections",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("google_email", sa.String(254), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=False),
        sa.Column("scopes", sa.String(1000), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_google_connections_deleted_at", "google_connections", ["deleted_at"])

    op.create_table(
        "staff_signatures",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("title", sa.String(120), server_default="", nullable=False),
        sa.Column("phone", sa.String(40), server_default="", nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_staff_signatures_deleted_at", "staff_signatures", ["deleted_at"])


def downgrade():
    op.drop_table("staff_signatures")
    op.drop_table("google_connections")
    op.drop_table("interviews")
