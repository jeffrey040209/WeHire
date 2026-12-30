"""Store interview lengths in seconds, including a 10-second test slot.

Revision ID: 0075_interview_duration_seconds
Revises: 0074_offers
"""
from alembic import op

revision = "0075_interview_duration_seconds"
down_revision = "0074_offers"
branch_labels = None
depends_on = None

TABLE = "interviews"
DURATION_CHECK = "interview_duration"


def upgrade() -> None:
    op.drop_constraint(DURATION_CHECK, TABLE, type_="check")
    op.alter_column(TABLE, "duration_minutes", new_column_name="duration_seconds")
    op.execute("UPDATE interviews SET duration_seconds = duration_seconds * 60")
    op.create_check_constraint(
        DURATION_CHECK, TABLE,
        "duration_seconds = 10 OR (duration_seconds BETWEEN 900 AND 28800 AND duration_seconds % 60 = 0)",
    )


def downgrade() -> None:
    # Fail before conversion if any 10-second slots exist, since minutes cannot represent them.
    op.create_check_constraint("interview_whole_minutes", TABLE, "duration_seconds >= 900")
    op.drop_constraint(DURATION_CHECK, TABLE, type_="check")
    op.drop_constraint("interview_whole_minutes", TABLE, type_="check")
    op.execute("UPDATE interviews SET duration_seconds = duration_seconds / 60")
    op.alter_column(TABLE, "duration_seconds", new_column_name="duration_minutes")
    op.create_check_constraint(DURATION_CHECK, TABLE, "duration_minutes BETWEEN 15 AND 480")
