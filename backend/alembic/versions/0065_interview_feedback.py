"""Interview feedback: the form an interview rates (its questions and competencies, copied when staff choose it)
and each interviewer's feedback, with the personal link an interviewer without a login fills it in through."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0065_interview_feedback"
down_revision = "0064_interview_competencies"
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
        "interview_feedback_forms",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("interview_id", sa.Integer(), sa.ForeignKey("interviews.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("level", sa.String(16), nullable=False, server_default=""),
        sa.Column("items", json, nullable=False),
        sa.Column("chosen_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        *_timestamps(),
        sa.CheckConstraint("kind IN ('technical', 'hr', 'both')", name="feedback_form_kind"),
    )
    op.create_index("ix_interview_feedback_forms_deleted_at", "interview_feedback_forms", ["deleted_at"])
    op.create_table(
        "interview_feedback",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("interview_id", sa.Integer(), sa.ForeignKey("interviews.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("interviewer_key", sa.String(320), nullable=False),
        sa.Column("interviewer_name", sa.String(80), nullable=False),
        sa.Column("interviewer_role", sa.String(80), nullable=False, server_default=""),
        sa.Column("interviewer_email", sa.String(254)),
        sa.Column("answers", json, nullable=False),
        sa.Column("recommendation", sa.String(16)),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("via", sa.String(8)),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("entered_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("link_hash", sa.String(64), unique=True),
        sa.Column("link_created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("link_expires_at", sa.DateTime(timezone=True)),
        sa.Column("link_revoked_at", sa.DateTime(timezone=True)),
        sa.Column("link_emailed_at", sa.DateTime(timezone=True)),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("interview_id", "interviewer_key", name="uq_interview_feedback_interviewer"),
        sa.CheckConstraint("status IN ('draft', 'submitted')", name="feedback_status"),
        sa.CheckConstraint("recommendation IS NULL OR recommendation IN ('strong_no', 'no', 'yes', 'strong_yes')",
                           name="feedback_recommendation"),
        sa.CheckConstraint("via IS NULL OR via IN ('self', 'link', 'hr')", name="feedback_via"),
    )
    op.create_index("ix_interview_feedback_interview_id", "interview_feedback", ["interview_id"])
    op.create_index("ix_interview_feedback_deleted_at", "interview_feedback", ["deleted_at"])


def downgrade():
    op.drop_index("ix_interview_feedback_deleted_at", table_name="interview_feedback")
    op.drop_index("ix_interview_feedback_interview_id", table_name="interview_feedback")
    op.drop_table("interview_feedback")
    op.drop_index("ix_interview_feedback_forms_deleted_at", table_name="interview_feedback_forms")
    op.drop_table("interview_feedback_forms")
