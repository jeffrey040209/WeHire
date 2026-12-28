"""Each interview keeps the questions and competencies it started with, so later rewrites never reach a held interview.

Interviews that already started get a marker saying their questions at the start aren't known: their feedback form
keeps the copy it was given, rather than following the Question Bank as it is now.

Revision ID: 0070_interview_question_snapshot
Revises: 0069_bank_coding_difficulty
"""
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0070_interview_question_snapshot"
down_revision = "0069_bank_coding_difficulty"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB, "postgresql")


def upgrade():
    op.add_column("interviews", sa.Column("question_snapshot", JSONType, nullable=True))
    now = datetime.now(UTC)
    interviews = sa.table("interviews", sa.column("question_snapshot", JSONType), sa.column("starts_at", sa.DateTime(timezone=True)))
    op.execute(interviews.update().where(interviews.c.starts_at <= now)
               .values(question_snapshot={"unknown": True, "at": now.isoformat()}))


def downgrade():
    op.drop_column("interviews", "question_snapshot")
