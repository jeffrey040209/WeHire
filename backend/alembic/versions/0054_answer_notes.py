"""Optional candidate note on each mandatory-question answer.

Candidates answer Yes / No / Need to discuss and may explain in a short note (for example "No, I can
start on 15 April"). The note is information for HR only; met or not met still comes from the answer.
"""
from alembic import op
import sqlalchemy as sa

revision = "0054_answer_notes"
down_revision = "0053_vacancy_levels"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("candidate_mandatory_answers", sa.Column("note", sa.Text(), nullable=True))
    op.create_check_constraint("candidate_mandatory_answer_note", "candidate_mandatory_answers",
        "note IS NULL OR (length(trim(note)) > 0 AND length(note) <= 1000)")


def downgrade():
    op.drop_constraint("candidate_mandatory_answer_note", "candidate_mandatory_answers", type_="check")
    op.drop_column("candidate_mandatory_answers", "note")
