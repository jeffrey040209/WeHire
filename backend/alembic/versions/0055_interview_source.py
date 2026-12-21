"""Version whose saved interview questions a switched vacancy reuses.

When staff switch an internal vacancy to external, a new version is opened without mandatory rules.
interview_source_id points at the approved version it came from; when the new version is approved with
the same role form and criteria, that version's saved interview questions are copied instead of drafted again.
"""
from alembic import op
import sqlalchemy as sa

revision = "0055_interview_source"
down_revision = "0054_answer_notes"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vacancy_configurations", sa.Column("interview_source_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_vacancy_configurations_interview_source", "vacancy_configurations",
        "vacancy_configurations", ["interview_source_id"], ["id"], ondelete="RESTRICT")


def downgrade():
    op.drop_constraint("fk_vacancy_configurations_interview_source", "vacancy_configurations", type_="foreignkey")
    op.drop_column("vacancy_configurations", "interview_source_id")
