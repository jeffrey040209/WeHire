"""Job offers and the files sent with them.

offers keeps one live offer per application: position, salary and period, start date, the reply-by date, the email's
document list, guideline and password line, CC addresses, and status draft -> sent -> accepted or declined.
offer_attachments holds the files the offer email carries.

Revision ID: 0074_offers
Revises: 0073_interview_decision
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0074_offers"
down_revision = "0073_interview_decision"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "offers",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("position", sa.String(200), nullable=False),
        sa.Column("salary", sa.Numeric(12, 2), nullable=True),
        sa.Column("salary_period", sa.String(8), nullable=False, server_default="month"),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("reply_by", sa.Date(), nullable=True),
        sa.Column("documents", postgresql.JSONB(), nullable=False),
        sa.Column("guideline", postgresql.JSONB(), nullable=False),
        sa.Column("password_hint", sa.String(200), nullable=False, server_default=""),
        sa.Column("cc", postgresql.JSONB(), nullable=False),
        sa.Column("decline_reason", sa.Text(), nullable=True),
        sa.Column("sent_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("responded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
        sa.CheckConstraint("status IN ('draft', 'sent', 'accepted', 'declined')", name="offer_status"),
        sa.CheckConstraint("salary_period IN ('month', 'year')", name="offer_salary_period"),
        sa.CheckConstraint("salary IS NULL OR salary >= 0", name="offer_salary"),
    )
    op.create_index("ix_offers_application_id", "offers", ["application_id"])
    op.create_index("ix_offers_vacancy_id", "offers", ["vacancy_id"])
    op.create_index("ix_offers_deleted_at", "offers", ["deleted_at"])
    op.create_index("uq_offers_live_application", "offers", ["application_id"], unique=True,
                    postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_table(
        "offer_attachments",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("offer_id", sa.Integer(), sa.ForeignKey("offers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("media_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_bytes", sa.LargeBinary(), nullable=False),
        *timestamps(),
        sa.CheckConstraint("size_bytes > 0", name="offer_attachment_size"),
    )
    op.create_index("ix_offer_attachments_offer_id", "offer_attachments", ["offer_id"])
    op.create_index("ix_offer_attachments_deleted_at", "offer_attachments", ["deleted_at"])


def downgrade() -> None:
    op.drop_table("offer_attachments")
    op.drop_table("offers")
