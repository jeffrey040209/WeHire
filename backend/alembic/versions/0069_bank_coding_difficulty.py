"""Each level's coding question gets a difficulty staff can choose: easy, medium or hard.

Existing levels start empty, meaning the level sets it (easy for interns and juniors, medium for seniors, hard for
leads and managers), so nothing changes until staff pick one.

Revision ID: 0069_bank_coding_difficulty
Revises: 0068_knowledge_files_only
"""
import sqlalchemy as sa
from alembic import op

revision = "0069_bank_coding_difficulty"
down_revision = "0068_knowledge_files_only"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("interview_question_banks", sa.Column("coding_difficulty", sa.String(8), nullable=False, server_default=""))
    op.create_check_constraint("coding_difficulty", "interview_question_banks",
                               "coding_difficulty IN ('', 'easy', 'medium', 'hard')")


def downgrade():
    op.drop_constraint("coding_difficulty", "interview_question_banks", type_="check")
    op.drop_column("interview_question_banks", "coding_difficulty")
