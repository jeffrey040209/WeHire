"""The decision staff record after an interview round: another round, an offer, hold or reject.

interviews gains decision, decision_remark, decided_by_id and decided_at. All are empty on existing rows.

Revision ID: 0073_interview_decision
Revises: 0072_account_settings
"""
import sqlalchemy as sa
from alembic import op

revision = "0073_interview_decision"
down_revision = "0072_account_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("interviews", sa.Column("decision", sa.String(16), nullable=True))
    op.add_column("interviews", sa.Column("decision_remark", sa.Text(), nullable=True))
    op.add_column("interviews", sa.Column("decided_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True))
    op.add_column("interviews", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("interview_decision", "interviews",
                               "decision IS NULL OR decision IN ('next_round', 'offer', 'hold', 'reject')")


def downgrade() -> None:
    op.drop_constraint("interview_decision", "interviews", type_="check")
    op.drop_column("interviews", "decided_at")
    op.drop_column("interviews", "decided_by_id")
    op.drop_column("interviews", "decision_remark")
    op.drop_column("interviews", "decision")
